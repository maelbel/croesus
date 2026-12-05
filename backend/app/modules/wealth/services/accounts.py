from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.ownership import scoped
from app.core.users import User
from app.modules.wealth.models.account import Account


def require_owned_account(db: Session, fields: dict, user: User) -> None:
    """validate_write hook for rows that reference an account: the account must belong to the
    current user. Another owner's account is reported as missing, like any other owned row."""
    account_id = fields.get("account_id")
    if account_id is None:
        return
    if scoped(db, Account, user).filter(Account.id == account_id).first() is None:
        raise HTTPException(status_code=404, detail="Account not found")
