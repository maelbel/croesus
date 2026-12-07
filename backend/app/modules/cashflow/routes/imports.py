from dataclasses import asdict
from pathlib import PurePath

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    UploadFile,
)
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.core.current_user import get_current_user
from app.core.database import get_db
from app.core.ownership import get_owned_or_404, scoped
from app.core.rate_limit import limiter
from app.core.users import User
from app.modules.cashflow.models import Import
from app.modules.cashflow.schemas.csv import (
    CsvLayout,
    Delimiter,
    FileInspection,
    SavedCsvLayout,
)
from app.modules.cashflow.schemas.imports import (
    ImportPreview,
    ImportRead,
    PreviewRow,
    ReconciliationRead,
)
from app.modules.cashflow.services.csv_import import (
    decode_csv,
    detect_layout,
    inspect_rows,
)
from app.modules.cashflow.services.errors import ImportFileError
from app.modules.cashflow.services.importer import (
    ImportPlan,
    PlannedRow,
    RowOutcome,
    can_undo,
    commit_import,
    is_ofx_file,
    plan_import,
    rehearse_import,
    save_csv_layout,
    saved_csv_layout,
    saved_csv_layouts,
    undo_import,
)
from app.modules.cashflow.services.ledger import (
    account_reconciliation,
    require_cash_account,
)
from app.modules.cashflow.services.ofx import MAX_FILE_BYTES
from app.modules.wealth.models import Account

router = APIRouter(prefix="/cashflow", tags=["cashflow"])

IMPORT_RATE_LIMIT = "30/minute"
_MULTIPART_OVERHEAD = 64 * 1024
_TOO_LARGE = f"The file is larger than {MAX_FILE_BYTES // (1024 * 1024)} MB."


def _read_upload(request: Request, file: UploadFile) -> bytes:
    # Refuse an obviously oversized request from its declared length before reading the file.
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > MAX_FILE_BYTES + _MULTIPART_OVERHEAD:
        raise HTTPException(status_code=413, detail=_TOO_LARGE)
    data = file.file.read(MAX_FILE_BYTES + 1)
    if len(data) > MAX_FILE_BYTES:
        raise HTTPException(status_code=413, detail=_TOO_LARGE)
    return data


def _file_name(file: UploadFile) -> str:
    return PurePath(file.filename or "statement").name[:255]


def _csv_layout(raw: str | None) -> CsvLayout | None:
    """The `csv_layout` form field: a JSON CsvLayout, required for CSV files only."""
    if not raw:
        return None
    try:
        return CsvLayout.model_validate_json(raw)
    except ValidationError as exc:
        reasons = "; ".join(error["msg"].removeprefix("Value error, ") for error in exc.errors())
        raise HTTPException(status_code=422, detail=f"Invalid CSV settings: {reasons}") from None


def _plan(
    db: Session, user: User, account_id: int, request: Request, file: UploadFile, csv_layout: CsvLayout | None
) -> tuple[Account, ImportPlan]:
    account = require_cash_account(db, user, account_id)
    data = _read_upload(request, file)
    try:
        return account, plan_import(db, account, data, _file_name(file), csv_layout)
    except ImportFileError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None


def _preview_row(row: PlannedRow, outcome: RowOutcome | None) -> PreviewRow:
    fields = asdict(row)
    existing = fields.pop("existing_category_id")
    if outcome is not None:
        fields |= asdict(outcome)
    elif row.status == "duplicate":
        fields["category_id"] = existing
    return PreviewRow(**fields)


def _preview_read(plan: ImportPlan, outcomes: list[RowOutcome] | None = None) -> ImportPreview:
    """`outcomes`, from rehearse_import, are the new rows' in order: what saving does to them."""
    pending = iter(outcomes or [])
    rows = [_preview_row(row, next(pending) if outcomes is not None and row.status == "new" else None) for row in plan.rows]
    dates = [row.date for row in plan.rows if row.date is not None]
    return ImportPreview(
        format=plan.statement.format,
        currency=plan.statement.currency,
        new_count=len(plan.new),
        duplicate_count=plan.duplicate_count,
        rejected_count=plan.rejected_count,
        rows=rows,
        reconciliation=ReconciliationRead(**asdict(plan.reconciliation)),
        date_from=min(dates, default=None),
        date_to=max(dates, default=None),
        sorted_by_rules=sum(o.category_by_rule for o in outcomes) if outcomes is not None else None,
        left_to_categorize=sum(o.left_to_categorize for o in outcomes) if outcomes is not None else None,
    )


def _import_read(bank_import: Import) -> ImportRead:
    return ImportRead(
        id=bank_import.id,
        account_id=bank_import.account_id,
        file_name=bank_import.file_name,
        format=bank_import.format,
        new_count=bank_import.new_count,
        duplicate_count=bank_import.duplicate_count,
        rejected_count=bank_import.rejected_count,
        balance=bank_import.balance,
        balance_date=bank_import.balance_date,
        imported_at=bank_import.imported_at,
        can_undo=can_undo(bank_import),
        check_status=bank_import.check_status,
        check_difference=bank_import.check_difference,
        undone_at=bank_import.undone_at,
        removed_count=bank_import.removed_count,
    )


@router.post("/imports/preview", response_model=ImportPreview)
@limiter.limit(IMPORT_RATE_LIMIT)
def preview_import(
    request: Request,
    account_id: int = Form(...),
    file: UploadFile = File(...),
    csv_layout: str | None = Form(None, description="JSON CsvLayout; required for a CSV file"),
    with_outcome: bool = Form(
        False,
        description="Also say what saving does to each new row (category, transfer, repayment, recurring "
        "payment), by rehearsing the save and undoing it; slower",
    ),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """What importing this OFX, QFX or CSV file would add, without saving anything. The file
    isn't kept: send it again to POST /cashflow/imports to confirm. Each row shows how it was
    read, so this is also the live check of a CSV layout."""
    account, plan = _plan(db, user, account_id, request, file, _csv_layout(csv_layout))
    outcomes = rehearse_import(db, account, plan, _file_name(file)) if with_outcome else None
    return _preview_read(plan, outcomes)


@router.post("/imports/inspect", response_model=FileInspection)
@limiter.limit(IMPORT_RATE_LIMIT)
def inspect_import(
    request: Request,
    account_id: int = Form(...),
    file: UploadFile = File(...),
    delimiter: Delimiter | None = Form(None, description="Split the rows with this separator instead"),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Whether the file is OFX or CSV. For CSV: its first lines split into cells, the settings
    Croesus guesses, and the layout saved for this account (if it still fits this file)."""
    account = require_cash_account(db, user, account_id)
    data = _read_upload(request, file)
    if is_ofx_file(data, _file_name(file)):
        return FileInspection(format="ofx")
    try:
        text = decode_csv(data)
        detected = detect_layout(text)
        saved = saved_csv_layout(db, account)
        split_with = delimiter or (saved.delimiter if saved else None) or detected.delimiter or ";"
        rows = inspect_rows(text, split_with)
    except ImportFileError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    column_count = max((len(row) for row in rows), default=0)
    return FileInspection(
        format="csv",
        rows=rows,
        column_count=column_count,
        detected=detected,
        saved_layout=saved,
        saved_layout_fits=saved is not None and saved.columns_needed() <= column_count,
    )


@router.post("/imports", response_model=ImportRead, status_code=201)
@limiter.limit(IMPORT_RATE_LIMIT)
def create_import(
    request: Request,
    account_id: int = Form(...),
    file: UploadFile = File(...),
    csv_layout: str | None = Form(None, description="JSON CsvLayout; required for a CSV file"),
    remember_layout: bool = Form(True, description="Keep the CSV layout for the account's next file"),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Import an OFX, QFX or CSV file into a cash account. Rows already imported are skipped. A
    CSV layout is remembered for the account's next file, unless remember_layout is false."""
    layout = _csv_layout(csv_layout)
    account, plan = _plan(db, user, account_id, request, file, layout)
    bank_import = commit_import(db, account, plan, _file_name(file), layout if remember_layout else None)
    db.commit()
    db.refresh(bank_import)
    return _import_read(bank_import)


@router.get("/imports", response_model=list[ImportRead])
def list_imports(
    account_id: int | None = Query(None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Past imports, newest first, undone ones included (marked with `undone_at`)."""
    query = scoped(db, Import, user)
    if account_id is not None:
        query = query.filter(Import.account_id == account_id)
    return [_import_read(i) for i in query.order_by(Import.imported_at.desc(), Import.id.desc())]


@router.delete("/imports/{import_id}", status_code=204)
def delete_import(import_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Undo an import: removes every transaction it added, even edited ones. Only within 30 days.
    The import stays in the history, marked undone."""
    bank_import = get_owned_or_404(db, Import, import_id, user, "Import")
    if bank_import.undone_at is not None:
        raise HTTPException(status_code=409, detail="This import has already been undone.")
    if not can_undo(bank_import):
        raise HTTPException(status_code=409, detail="Imports can only be undone within 30 days.")
    undo_import(db, bank_import)
    db.commit()


@router.get("/csv-layouts", response_model=list[SavedCsvLayout])
def list_csv_layouts(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """The CSV layout saved for each account, the one its next CSV file is read with."""
    return [
        SavedCsvLayout(account_id=row.account_id, layout=layout, updated_at=row.updated_at)
        for row, layout in saved_csv_layouts(db, user.id)
    ]


@router.put("/csv-layouts/{account_id}", response_model=SavedCsvLayout)
def save_layout(
    account_id: int, layout: CsvLayout, db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    """Save how this account's CSV files are read; its next CSV file starts from it."""
    account = require_cash_account(db, user, account_id)
    row = save_csv_layout(db, account, layout)
    db.commit()
    db.refresh(row)
    return SavedCsvLayout(account_id=row.account_id, layout=layout, updated_at=row.updated_at)


@router.get("/accounts/{account_id}/reconciliation", response_model=ReconciliationRead)
def get_reconciliation(account_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """The account's ledger against the balance in its most recent imported file."""
    require_cash_account(db, user, account_id)
    return ReconciliationRead(**asdict(account_reconciliation(db, account_id)))
