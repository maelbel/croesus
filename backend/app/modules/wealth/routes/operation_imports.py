from dataclasses import asdict
from datetime import UTC, datetime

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
from sqlalchemy.orm import Session

from app.core.current_user import get_current_user
from app.core.database import get_db
from app.core.ownership import get_owned_or_404, scoped
from app.core.rate_limit import limiter
from app.core.users import User
from app.modules.wealth.models import Account, OperationImport, OperationType
from app.modules.wealth.schemas.operation_import import (
    IncomeCostsRead,
    OperationCsvLayout,
    OperationFileInspection,
    OperationImportPreview,
    OperationImportRead,
    OperationPage,
    OperationPreviewRow,
    OperationRead,
    PeriodRead,
    SavedOperationCsvLayout,
    TypeLabelRead,
)
from app.modules.wealth.services.accounts import require_broker_account
from app.modules.wealth.services.derived_holdings import recompute_if_derived
from app.modules.wealth.services.operation_import.csv import detect_operation_layout
from app.modules.wealth.services.operation_import.importer import (
    OperationPlan,
    PlannedOperation,
    can_undo,
    commit_operations,
    date_range,
    list_operations,
    plan_operations,
    saved_operation_layout,
    saved_operation_layouts,
    type_labels,
    undo_operations,
)
from app.modules.wealth.services.operation_ledger import income_costs
from app.platform.file_import.csv import Delimiter, decode_csv, inspect_rows
from app.platform.file_import.errors import ImportFileError
from app.platform.file_import.ofx import is_ofx_file
from app.platform.file_import.uploads import (
    IMPORT_RATE_LIMIT,
    layout_from_form,
    read_upload,
    upload_file_name,
)

router = APIRouter(prefix="/accounts/{account_id}", tags=["operations"])
# Across all of the user's accounts, for the Import page.
all_accounts_router = APIRouter(tags=["operations"])

_LAYOUT_FIELD = Form(None, description="JSON OperationCsvLayout; required for a CSV file")
MAX_PAGE = 200


def _file_name(file: UploadFile) -> str:
    return upload_file_name(file, "operations")


def _plan(
    db: Session, user: User, account_id: int, request: Request, file: UploadFile, layout: OperationCsvLayout | None
) -> tuple[Account, OperationPlan]:
    account = require_broker_account(db, user, account_id)
    data = read_upload(request, file)
    try:
        return account, plan_operations(db, account, data, _file_name(file), layout)
    except ImportFileError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None


def _row_read(row: PlannedOperation) -> OperationPreviewRow:
    operation = row.operation
    if operation is None:
        return OperationPreviewRow(
            status="rejected", date=None, type=None, name=None, isin=None, symbol=None, asset_id=None,
            quantity=None, price=None, fees=None, amount=None, label=None, reason=row.reason,
        )
    return OperationPreviewRow(
        status=row.status,
        date=operation.date,
        type=operation.type,
        name=operation.name,
        isin=operation.isin,
        symbol=operation.symbol,
        asset_id=row.asset_id,
        quantity=operation.quantity,
        price=operation.price,
        fees=operation.fees,
        amount=operation.amount,
        split_ratio=operation.split_ratio,
        label=operation.label,
    )


def _preview_read(plan: OperationPlan, layout: OperationCsvLayout | None) -> OperationImportPreview:
    date_from, date_to = date_range(plan)
    return OperationImportPreview(
        format=plan.statement.format,
        currency=plan.statement.currency,
        new_count=len(plan.new),
        duplicate_count=plan.duplicate_count,
        rejected_count=plan.rejected_count,
        ignored_count=plan.statement.ignored_count,
        rows=[_row_read(row) for row in plan.rows],
        type_labels=[
            TypeLabelRead(label=label, count=count, type=choice, guessed=guessed)
            for label, count, choice, guessed in type_labels(plan, layout)
        ],
        date_from=date_from,
        date_to=date_to,
    )


def _import_read(record: OperationImport) -> OperationImportRead:
    return OperationImportRead(
        id=record.id,
        account_id=record.account_id,
        file_name=record.file_name,
        format=record.format,
        new_count=record.new_count,
        duplicate_count=record.duplicate_count,
        rejected_count=record.rejected_count,
        imported_at=record.imported_at,
        can_undo=can_undo(record),
        undone_at=record.undone_at,
        removed_count=record.removed_count,
    )


@router.post("/operation-imports/inspect", response_model=OperationFileInspection)
@limiter.limit(IMPORT_RATE_LIMIT)
def inspect_operations(
    request: Request,
    account_id: int,
    file: UploadFile = File(...),
    delimiter: Delimiter | None = Form(None, description="Split the rows with this separator instead"),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Whether the file is OFX or CSV. For CSV: its first lines split into cells, the settings
    Croesus guesses, and the layout saved for this account (if it still fits this file)."""
    account = require_broker_account(db, user, account_id)
    data = read_upload(request, file)
    if is_ofx_file(data, _file_name(file)):
        return OperationFileInspection(format="ofx")
    try:
        text = decode_csv(data)
        detected = detect_operation_layout(text)
        saved = saved_operation_layout(db, account)
        split_with = delimiter or (saved.delimiter if saved else None) or detected.delimiter or ";"
        rows = inspect_rows(text, split_with)
    except ImportFileError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    column_count = max((len(row) for row in rows), default=0)
    return OperationFileInspection(
        format="csv",
        rows=rows,
        column_count=column_count,
        detected=detected,
        saved_layout=saved,
        saved_layout_fits=saved is not None and saved.columns_needed() <= column_count,
    )


@router.post("/operation-imports/preview", response_model=OperationImportPreview)
@limiter.limit(IMPORT_RATE_LIMIT)
def preview_operations(
    request: Request,
    account_id: int,
    file: UploadFile = File(...),
    csv_layout: str | None = _LAYOUT_FIELD,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """What importing this history file would add, without saving anything: each row new, a
    duplicate or rejected (with why), and for a CSV file each type label with the type its rows
    get. The file isn't kept: send it again to confirm."""
    layout = layout_from_form(OperationCsvLayout, csv_layout)
    _, plan = _plan(db, user, account_id, request, file, layout)
    return _preview_read(plan, layout)


@router.post("/operation-imports", response_model=OperationImportRead, status_code=201)
@limiter.limit(IMPORT_RATE_LIMIT)
def create_operation_import(
    request: Request,
    account_id: int,
    file: UploadFile = File(...),
    csv_layout: str | None = _LAYOUT_FIELD,
    remember_layout: bool = Form(True, description="Keep the CSV layout for the account's next file"),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Add the file's new operations to the account's ledger. Rows already imported are skipped.
    If the account's holdings are computed from its operations, they are recomputed."""
    layout = layout_from_form(OperationCsvLayout, csv_layout)
    account, plan = _plan(db, user, account_id, request, file, layout)
    record = commit_operations(db, account, plan, _file_name(file), layout if remember_layout else None)
    recompute_if_derived(db, account)
    db.commit()
    db.refresh(record)
    return _import_read(record)


@router.get("/operation-imports", response_model=list[OperationImportRead])
def list_operation_imports(account_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """The account's past operations imports, newest first, undone ones included."""
    require_broker_account(db, user, account_id)
    query = db.query(OperationImport).filter(OperationImport.user_id == user.id, OperationImport.account_id == account_id)
    return [_import_read(r) for r in query.order_by(OperationImport.imported_at.desc(), OperationImport.id.desc())]


@router.delete("/operation-imports/{import_id}", status_code=204)
def undo_operation_import(
    account_id: int, import_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    """Undo an import: removes every operation it added. Only within 30 days. The import stays in
    the history, marked undone. If the account's holdings are computed from its operations, they
    are recomputed."""
    record = get_owned_or_404(db, OperationImport, import_id, user, "Import")
    if record.account_id != account_id:
        raise HTTPException(status_code=404, detail="Import not found")
    if record.undone_at is not None:
        raise HTTPException(status_code=409, detail="This import has already been undone.")
    if not can_undo(record):
        raise HTTPException(status_code=409, detail="Imports can only be undone within 30 days.")
    undo_operations(db, record)
    recompute_if_derived(db, require_broker_account(db, user, account_id))
    db.commit()


@all_accounts_router.get("/operation-imports", response_model=list[OperationImportRead])
def list_all_operation_imports(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Past operations imports into every account, newest first, undone ones included."""
    query = scoped(db, OperationImport, user)
    return [_import_read(r) for r in query.order_by(OperationImport.imported_at.desc(), OperationImport.id.desc())]


@all_accounts_router.get("/operation-csv-layouts", response_model=list[SavedOperationCsvLayout])
def list_operation_csv_layouts(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """The operations CSV layout saved for each account, the one its next CSV file is read with."""
    return [
        SavedOperationCsvLayout(account_id=row.account_id, layout=layout, updated_at=row.updated_at)
        for row, layout in saved_operation_layouts(db, user.id)
    ]


@router.get("/operations", response_model=OperationPage)
def get_operations(
    account_id: int,
    type: list[OperationType] | None = Query(None, description="Only these types"),
    limit: int = Query(50, ge=1, le=MAX_PAGE),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """The account's operations, newest first. Readable on another member's shared account (#205)."""
    require_broker_account(db, user, account_id, read_only=True)
    items, total = list_operations(db, account_id, type, limit, offset)
    return OperationPage(items=[OperationRead.model_validate(item, from_attributes=True) for item in items], total=total)


@router.get("/income-costs", response_model=IncomeCostsRead)
def get_income_costs(account_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """The account's dividends, interest, fees, taxes and realized gains, from its operations: over
    the last 12 months and since its first operation. Readable on another member's shared account
    (#205)."""
    require_broker_account(db, user, account_id, read_only=True)
    result = income_costs(db, account_id, datetime.now(UTC).date())
    return IncomeCostsRead(
        first_operation=result.first_operation,
        last_12_months=PeriodRead(**asdict(result.last_12_months)),
        since_start=PeriodRead(**asdict(result.since_start)),
    )
