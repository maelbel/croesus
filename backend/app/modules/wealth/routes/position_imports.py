from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from sqlalchemy.orm import Session

from app.core.current_user import get_current_user
from app.core.database import get_db
from app.core.ownership import get_owned_or_404, scoped
from app.core.rate_limit import limiter
from app.core.users import User
from app.modules.wealth.models import Account, PositionImport
from app.modules.wealth.routes.holding_review import holding_change, missing_holding
from app.modules.wealth.schemas.position_import import (
    PositionCsvLayout,
    PositionFileInspection,
    PositionImportPreview,
    PositionImportRead,
    RejectedPosition,
    SavedPositionCsvLayout,
)
from app.modules.wealth.services.accounts import require_broker_account
from app.modules.wealth.services.derived_holdings import require_manual_holdings
from app.modules.wealth.services.position_import.csv import detect_position_layout
from app.modules.wealth.services.position_import.importer import (
    PositionPlan,
    can_undo,
    commit_positions,
    has_later_import,
    plan_positions,
    saved_position_layout,
    saved_position_layouts,
    undo_positions,
)
from app.platform.file_import.csv import Delimiter, decode_csv, inspect_rows
from app.platform.file_import.errors import ImportFileError
from app.platform.file_import.ofx import is_ofx_file
from app.platform.file_import.uploads import (
    IMPORT_RATE_LIMIT,
    layout_from_form,
    read_upload,
    upload_file_name,
)

router = APIRouter(prefix="/accounts/{account_id}/position-imports", tags=["position-imports"])
# Across all of the user's accounts, for the Import page.
all_accounts_router = APIRouter(tags=["position-imports"])

_LAYOUT_FIELD = Form(None, description="JSON PositionCsvLayout; required for a CSV file")


def _manual_account(db: Session, user: User, account_id: int) -> Account:
    """The account, whose holdings must not be computed from its operations."""
    account = require_broker_account(db, user, account_id)
    require_manual_holdings(account)
    return account


def _plan(
    db: Session, user: User, account_id: int, request: Request, file: UploadFile, layout: PositionCsvLayout | None
) -> tuple[Account, PositionPlan]:
    account = _manual_account(db, user, account_id)
    data = read_upload(request, file)
    try:
        return account, plan_positions(db, account, data, upload_file_name(file, "positions"), layout)
    except ImportFileError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None


def _preview_read(plan: PositionPlan) -> PositionImportPreview:
    row_word = "Line" if plan.statement.format == "csv" else "Position"
    return PositionImportPreview(
        format=plan.statement.format,
        currency=plan.statement.currency,
        added_count=plan.count("added"),
        changed_count=plan.count("changed"),
        unchanged_count=plan.count("unchanged"),
        rejected_count=len(plan.statement.rejected),
        holdings=[holding_change(holding) for holding in plan.holdings],
        missing=[missing_holding(asset) for asset in plan.missing],
        rejected=[RejectedPosition(reason=f"{row_word} {row.index}: {row.reason}") for row in plan.statement.rejected],
    )


def _import_read(record: PositionImport) -> PositionImportRead:
    return PositionImportRead(
        id=record.id,
        account_id=record.account_id,
        file_name=record.file_name,
        format=record.format,
        added_count=record.added_count,
        changed_count=record.changed_count,
        removed_count=record.removed_count,
        unchanged_count=record.unchanged_count,
        rejected_count=record.rejected_count,
        imported_at=record.imported_at,
        can_undo=can_undo(record),
        undone_at=record.undone_at,
    )


@router.post("/inspect", response_model=PositionFileInspection)
@limiter.limit(IMPORT_RATE_LIMIT)
def inspect_positions(
    request: Request,
    account_id: int,
    file: UploadFile = File(...),
    delimiter: Delimiter | None = Form(None, description="Split the rows with this separator instead"),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Whether the file is OFX or CSV. For CSV: its first lines split into cells, the settings
    Croesus guesses, and the layout saved for this account (if it still fits this file)."""
    account = _manual_account(db, user, account_id)
    data = read_upload(request, file)
    if is_ofx_file(data, upload_file_name(file, "positions")):
        return PositionFileInspection(format="ofx")
    try:
        text = decode_csv(data)
        detected = detect_position_layout(text)
        saved = saved_position_layout(db, account)
        split_with = delimiter or (saved.delimiter if saved else None) or detected.delimiter or ";"
        rows = inspect_rows(text, split_with)
    except ImportFileError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    column_count = max((len(row) for row in rows), default=0)
    return PositionFileInspection(
        format="csv",
        rows=rows,
        column_count=column_count,
        detected=detected,
        saved_layout=saved,
        saved_layout_fits=saved is not None and saved.columns_needed() <= column_count,
    )


@router.post("/preview", response_model=PositionImportPreview)
@limiter.limit(IMPORT_RATE_LIMIT)
def preview_positions(
    request: Request,
    account_id: int,
    file: UploadFile = File(...),
    csv_layout: str | None = _LAYOUT_FIELD,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """What importing this positions file would change, without saving anything: holdings
    added, changed (quantity, unit cost) or unchanged, and those missing from the file. The file
    isn't kept: send it again to confirm."""
    _, plan = _plan(db, user, account_id, request, file, layout_from_form(PositionCsvLayout, csv_layout))
    return _preview_read(plan)


@router.post("", response_model=PositionImportRead, status_code=201)
@limiter.limit(IMPORT_RATE_LIMIT)
def create_position_import(
    request: Request,
    account_id: int,
    file: UploadFile = File(...),
    csv_layout: str | None = _LAYOUT_FIELD,
    remember_layout: bool = Form(True, description="Keep the CSV layout for the account's next file"),
    remove_ids: list[int] = Form(
        [], description="Holdings missing from the file to remove; any other missing holding is kept"
    ),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Update the account's holdings from an OFX, QFX or CSV positions file. Holdings missing
    from the file are only removed when listed in remove_ids."""
    layout = layout_from_form(PositionCsvLayout, csv_layout)
    account, plan = _plan(db, user, account_id, request, file, layout)
    try:
        record = commit_positions(
            db, account, plan, upload_file_name(file, "positions"), set(remove_ids), layout if remember_layout else None
        )
    except ImportFileError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    db.commit()
    db.refresh(record)
    return _import_read(record)


@router.get("", response_model=list[PositionImportRead])
def list_position_imports(account_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """The account's past positions imports, newest first, undone ones included."""
    require_broker_account(db, user, account_id)
    query = scoped(db, PositionImport, user).filter(PositionImport.account_id == account_id)
    return [_import_read(r) for r in query.order_by(PositionImport.imported_at.desc(), PositionImport.id.desc())]


@router.delete("/{import_id}", status_code=204)
def undo_position_import(
    account_id: int, import_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    """Undo an import: the account's holdings go back to what they were before it, even if edited
    since. Only within 30 days, and only the account's most recent import still in place."""
    record = get_owned_or_404(db, PositionImport, import_id, user, "Import")
    if record.account_id != account_id:
        raise HTTPException(status_code=404, detail="Import not found")
    if record.undone_at is not None:
        raise HTTPException(status_code=409, detail="This import has already been undone.")
    if not can_undo(record):
        raise HTTPException(status_code=409, detail="Imports can only be undone within 30 days.")
    require_manual_holdings(get_owned_or_404(db, Account, account_id, user, "Account"))
    if has_later_import(db, record):
        raise HTTPException(status_code=409, detail="Undo this account's more recent import first.")
    undo_positions(db, record)
    db.commit()


@all_accounts_router.get("/position-imports", response_model=list[PositionImportRead])
def list_all_position_imports(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Past positions imports into every account, newest first, undone ones included."""
    query = scoped(db, PositionImport, user)
    return [_import_read(r) for r in query.order_by(PositionImport.imported_at.desc(), PositionImport.id.desc())]


@all_accounts_router.get("/position-csv-layouts", response_model=list[SavedPositionCsvLayout])
def list_position_csv_layouts(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """The positions CSV layout saved for each account, the one its next CSV file is read with."""
    return [
        SavedPositionCsvLayout(account_id=row.account_id, layout=layout, updated_at=row.updated_at)
        for row, layout in saved_position_layouts(db, user.id)
    ]
