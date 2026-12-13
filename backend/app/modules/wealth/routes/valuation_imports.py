"""Importing valuation history from a spreadsheet (#174). Not under one account like the other
imports: one file covers several of the user's own accounts."""

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from sqlalchemy.orm import Session

from app.core.current_user import get_current_user
from app.core.database import get_db
from app.core.ownership import get_owned_or_404, scoped
from app.core.rate_limit import limiter
from app.core.users import User
from app.modules.wealth.models import ValuationImport
from app.modules.wealth.schemas.valuation_import import (
    AccountChoice,
    RejectedValue,
    ValuationFileInspection,
    ValuationImportPreview,
    ValuationImportRead,
    ValuationLayout,
    ValueChange,
)
from app.modules.wealth.services.valuation_import.detect import detect_valuation_layout
from app.modules.wealth.services.valuation_import.importer import (
    ValuationPlan,
    can_undo,
    commit_valuations,
    has_later_import,
    own_accounts,
    plan_valuations,
    saved_layout,
    undo_valuations,
)
from app.modules.wealth.services.valuation_import.sheet import (
    preview_rows,
    read_sheet_file,
)
from app.platform.file_import.csv import Delimiter
from app.platform.file_import.errors import ImportFileError
from app.platform.file_import.uploads import (
    IMPORT_RATE_LIMIT,
    layout_from_form,
    read_upload,
    upload_file_name,
)

router = APIRouter(prefix="/valuation-imports", tags=["valuation-imports"])

_LAYOUT_FIELD = Form(..., description="JSON ValuationLayout")
_UPDATE_FIELD = Form(True, description="Also change the days that already have a different value")


def _layout(raw: str) -> ValuationLayout:
    layout = layout_from_form(ValuationLayout, raw)
    if layout is None:
        raise HTTPException(status_code=422, detail="Choose how to read the file first.")
    return layout


def _plan(
    db: Session, user: User, request: Request, file: UploadFile, layout: ValuationLayout, update_existing: bool
) -> ValuationPlan:
    accounts = own_accounts(db, user)
    # Another member's shared account, or any id that isn't the user's: as for any owned row.
    if any(account_id is not None and account_id not in accounts for account_id in layout.accounts.values()):
        raise HTTPException(status_code=404, detail="Account not found")
    data = read_upload(request, file)
    try:
        return plan_valuations(db, accounts, data, layout, update_existing)
    except ImportFileError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None


def _preview_read(plan: ValuationPlan) -> ValuationImportPreview:
    return ValuationImportPreview(
        format=plan.sheet.format,
        sheet=plan.sheet.sheet,
        labels=plan.read.labels,
        unmapped=plan.read.unmapped,
        added_count=plan.count("added"),
        changed_count=plan.count("changed"),
        unchanged_count=plan.count("unchanged"),
        skipped_count=plan.skipped_count,
        rejected_count=len(plan.read.rejected),
        values=[
            ValueChange(
                status=planned.status,
                account_id=planned.read.account_id,
                date=planned.read.date,
                value=planned.read.value,
                file_value=planned.read.file_value,
                previous_value=planned.existing.value if planned.existing is not None else None,
                replaces_computed=planned.computed.value if planned.computed is not None else None,
            )
            for planned in plan.values
        ],
        rejected=[RejectedValue(reason=rejected.reason) for rejected in plan.read.rejected],
    )


def _import_read(record: ValuationImport) -> ValuationImportRead:
    return ValuationImportRead(
        id=record.id,
        account_ids=record.account_ids,
        file_name=record.file_name,
        format=record.format,
        added_count=record.added_count,
        changed_count=record.changed_count,
        unchanged_count=record.unchanged_count,
        skipped_count=record.skipped_count,
        rejected_count=record.rejected_count,
        imported_at=record.imported_at,
        can_undo=can_undo(record),
        undone_at=record.undone_at,
    )


@router.post("/inspect", response_model=ValuationFileInspection)
@limiter.limit(IMPORT_RATE_LIMIT)
def inspect_valuation_file(
    request: Request,
    file: UploadFile = File(...),
    sheet: str | None = Form(None, description="XLSX: show this sheet instead"),
    delimiter: Delimiter | None = Form(None, description="CSV: split the rows with this separator instead"),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Whether the file is CSV or XLSX, its first lines split into cells, the settings Croesus
    guesses, the user's saved layout (if it still fits this file) and the accounts values can go
    into: the user's own, never another member's shared one."""
    accounts = own_accounts(db, user)
    data = read_upload(request, file)
    saved = saved_layout(db, user, accounts)
    try:
        parsed = read_sheet_file(
            data,
            sheet=sheet or (saved.sheet if saved else None),
            delimiter=delimiter or (saved.delimiter if saved else None),
        )
    except ImportFileError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    rows = preview_rows(parsed)
    column_count = max((len(row) for row in rows), default=0)
    return ValuationFileInspection(
        format=parsed.format,
        sheets=parsed.sheets,
        sheet=parsed.sheet,
        rows=rows,
        column_count=column_count,
        detected=detect_valuation_layout(parsed),
        saved_layout=saved,
        saved_layout_fits=saved is not None and saved.columns_needed() <= column_count,
        accounts=[
            AccountChoice(id=account.id, name=account.name, type=account.type, currency=account.currency)
            for account in accounts.values()
        ],
    )


@router.post("/preview", response_model=ValuationImportPreview)
@limiter.limit(IMPORT_RATE_LIMIT)
def preview_valuation_import(
    request: Request,
    file: UploadFile = File(...),
    layout: str = _LAYOUT_FIELD,
    update_existing: bool = _UPDATE_FIELD,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """What importing the spreadsheet would save, without saving anything: each value added,
    changed, unchanged or skipped, the account names still to map, and the values that can't be
    read, with the reason. The file isn't kept: send it again to confirm."""
    return _preview_read(_plan(db, user, request, file, _layout(layout), update_existing))


@router.post("", response_model=ValuationImportRead, status_code=201)
@limiter.limit(IMPORT_RATE_LIMIT)
def create_valuation_import(
    request: Request,
    file: UploadFile = File(...),
    layout: str = _LAYOUT_FIELD,
    update_existing: bool = _UPDATE_FIELD,
    remember_layout: bool = Form(True, description="Keep the layout for the next file"),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Save the spreadsheet's values into the user's accounts. Every account name the file has
    must be mapped to an account or skipped first."""
    parsed_layout = _layout(layout)
    plan = _plan(db, user, request, file, parsed_layout, update_existing)
    try:
        record = commit_valuations(
            db, user, plan, upload_file_name(file, "valuations"), parsed_layout if remember_layout else None
        )
    except ImportFileError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    db.commit()
    db.refresh(record)
    return _import_read(record)


@router.get("", response_model=list[ValuationImportRead])
def list_valuation_imports(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """The user's past spreadsheet imports, newest first, undone ones included."""
    query = scoped(db, ValuationImport, user)
    return [_import_read(r) for r in query.order_by(ValuationImport.imported_at.desc(), ValuationImport.id.desc())]


@router.delete("/{import_id}", status_code=204)
def undo_valuation_import(import_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Undo an import: the values it added go, those it changed get their value back, even if
    edited since. Only within 30 days, and not while a later import into one of the same accounts
    is still in place."""
    record = get_owned_or_404(db, ValuationImport, import_id, user, "Import")
    if record.undone_at is not None:
        raise HTTPException(status_code=409, detail="This import has already been undone.")
    if not can_undo(record):
        raise HTTPException(status_code=409, detail="Imports can only be undone within 30 days.")
    if has_later_import(db, record):
        raise HTTPException(status_code=409, detail="Undo the more recent spreadsheet import into these accounts first.")
    undo_valuations(db, record)
    db.commit()

