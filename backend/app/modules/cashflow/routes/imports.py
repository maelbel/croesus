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
from sqlalchemy.orm import Session

from app.core.current_user import get_current_user
from app.core.database import get_db
from app.core.ownership import get_owned_or_404, scoped
from app.core.rate_limit import limiter
from app.core.users import User
from app.modules.cashflow.models import Import
from app.modules.cashflow.schemas.imports import (
    ImportPreview,
    ImportRead,
    PreviewRow,
    ReconciliationRead,
)
from app.modules.cashflow.services.importer import (
    ImportPlan,
    can_undo,
    commit_import,
    plan_import,
    undo_import,
)
from app.modules.cashflow.services.ledger import (
    account_reconciliation,
    require_cash_account,
)
from app.modules.cashflow.services.ofx import MAX_FILE_BYTES, OfxError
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


def _plan(db: Session, user: User, account_id: int, request: Request, file: UploadFile) -> tuple[Account, ImportPlan]:
    account = require_cash_account(db, user, account_id)
    data = _read_upload(request, file)
    try:
        return account, plan_import(db, account, data)
    except OfxError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None


def _preview_read(plan: ImportPlan) -> ImportPreview:
    return ImportPreview(
        format=plan.statement.format,
        currency=plan.statement.currency,
        new_count=len(plan.new),
        duplicate_count=plan.duplicate_count,
        rejected_count=plan.rejected_count,
        rows=[PreviewRow(**asdict(row)) for row in plan.rows],
        reconciliation=ReconciliationRead(**asdict(plan.reconciliation)),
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
    )


@router.post("/imports/preview", response_model=ImportPreview)
@limiter.limit(IMPORT_RATE_LIMIT)
def preview_import(
    request: Request,
    account_id: int = Form(...),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """What importing this OFX/QFX file would add, without saving anything. The file isn't kept:
    send it again to POST /cashflow/imports to confirm."""
    _, plan = _plan(db, user, account_id, request, file)
    return _preview_read(plan)


@router.post("/imports", response_model=ImportRead, status_code=201)
@limiter.limit(IMPORT_RATE_LIMIT)
def create_import(
    request: Request,
    account_id: int = Form(...),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Import an OFX/QFX file into a cash account. Rows already imported are skipped."""
    account, plan = _plan(db, user, account_id, request, file)
    file_name = PurePath(file.filename or "statement.ofx").name[:255]
    bank_import = commit_import(db, account, plan, file_name)
    db.commit()
    db.refresh(bank_import)
    return _import_read(bank_import)


@router.get("/imports", response_model=list[ImportRead])
def list_imports(
    account_id: int | None = Query(None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Past imports, newest first."""
    query = scoped(db, Import, user)
    if account_id is not None:
        query = query.filter(Import.account_id == account_id)
    return [_import_read(i) for i in query.order_by(Import.imported_at.desc(), Import.id.desc())]


@router.delete("/imports/{import_id}", status_code=204)
def delete_import(import_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Undo an import: removes every transaction it added, even edited ones. Only within 30 days."""
    bank_import = get_owned_or_404(db, Import, import_id, user, "Import")
    if not can_undo(bank_import):
        raise HTTPException(status_code=409, detail="Imports can only be undone within 30 days.")
    undo_import(db, bank_import)
    db.commit()


@router.get("/accounts/{account_id}/reconciliation", response_model=ReconciliationRead)
def get_reconciliation(account_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """The account's ledger against the balance in its most recent imported file."""
    require_cash_account(db, user, account_id)
    return ReconciliationRead(**asdict(account_reconciliation(db, account_id)))
