from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.core.current_user import get_current_user
from app.core.database import get_db
from app.core.ownership import get_owned_or_404, scoped
from app.core.rate_limit import limiter
from app.core.users import User
from app.modules.wealth.models import Account, PositionImport
from app.modules.wealth.schemas.position_import import (
    HoldingChange,
    MissingHolding,
    PositionCsvLayout,
    PositionFileInspection,
    PositionImportPreview,
    PositionImportRead,
    RejectedPosition,
)
from app.modules.wealth.services.position_import.csv import detect_position_layout
from app.modules.wealth.services.position_import.importer import (
    POSITION_ACCOUNT_TYPES,
    PlannedHolding,
    PositionPlan,
    can_undo,
    commit_positions,
    has_later_import,
    plan_positions,
    saved_position_layout,
    undo_positions,
)
from app.platform.file_import.csv import Delimiter, decode_csv, inspect_rows
from app.platform.file_import.errors import ImportFileError
from app.platform.file_import.ofx import is_ofx_file
from app.platform.file_import.uploads import (
    IMPORT_RATE_LIMIT,
    read_upload,
    upload_file_name,
)

router = APIRouter(prefix="/accounts/{account_id}/position-imports", tags=["position-imports"])

_LAYOUT_FIELD = Form(None, description="JSON PositionCsvLayout; required for a CSV file")


def _investment_account(db: Session, user: User, account_id: int) -> Account:
    account = scoped(db, Account, user).filter(Account.id == account_id).first()
    if account is None:
        raise HTTPException(status_code=404, detail="Account not found")
    if account.type not in POSITION_ACCOUNT_TYPES:
        raise HTTPException(
            status_code=422, detail="Positions can only be imported into a PEA, brokerage, PER or crypto account."
        )
    return account


def _layout(raw: str | None) -> PositionCsvLayout | None:
    if not raw:
        return None
    try:
        return PositionCsvLayout.model_validate_json(raw)
    except ValidationError as exc:
        reasons = "; ".join(error["msg"].removeprefix("Value error, ") for error in exc.errors())
        raise HTTPException(status_code=422, detail=f"Invalid CSV settings: {reasons}") from None


def _plan(
    db: Session, user: User, account_id: int, request: Request, file: UploadFile, layout: PositionCsvLayout | None
) -> tuple[Account, PositionPlan]:
    account = _investment_account(db, user, account_id)
    data = read_upload(request, file)
    try:
        return account, plan_positions(db, account, data, upload_file_name(file, "positions"), layout)
    except ImportFileError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None


def _holding_read(holding: PlannedHolding) -> HoldingChange:
    return HoldingChange(
        status=holding.status,
        asset_id=holding.asset.id if holding.asset is not None else None,
        matched_by=holding.matched_by,
        name=holding.asset.name if holding.asset is not None else holding.position.name,
        isin=holding.isin,
        symbol=holding.symbol,
        asset_class=holding.asset_class,
        quantity=holding.quantity,
        unit_cost=holding.unit_cost,
        unit_cost_from_price=holding.unit_cost_from_price,
        price=holding.position.price,
        previous_quantity=holding.previous_quantity,
        previous_unit_cost=holding.previous_unit_cost,
        unpriced=holding.unpriced,
    )


def _preview_read(plan: PositionPlan) -> PositionImportPreview:
    row_word = "Line" if plan.statement.format == "csv" else "Position"
    return PositionImportPreview(
        format=plan.statement.format,
        currency=plan.statement.currency,
        added_count=plan.count("added"),
        changed_count=plan.count("changed"),
        unchanged_count=plan.count("unchanged"),
        rejected_count=len(plan.statement.rejected),
        holdings=[_holding_read(holding) for holding in plan.holdings],
        missing=[
            MissingHolding(asset_id=a.id, name=a.name, isin=a.isin, symbol=a.symbol, quantity=a.quantity)
            for a in plan.missing
        ],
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
    account = _investment_account(db, user, account_id)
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
    _, plan = _plan(db, user, account_id, request, file, _layout(csv_layout))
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
    layout = _layout(csv_layout)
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
    _investment_account(db, user, account_id)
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
    if has_later_import(db, record):
        raise HTTPException(status_code=409, detail="Undo this account's more recent import first.")
    undo_positions(db, record)
    db.commit()
