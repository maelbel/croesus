from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.household import readable
from app.core.ownership import scoped
from app.core.users import User
from app.modules.wealth.models.account import Account, AccountType

# The accounts a broker's positions or operations file can be imported into.
BROKER_ACCOUNT_TYPES = frozenset({AccountType.PEA, AccountType.BROKERAGE, AccountType.PER, AccountType.CRYPTO})


def require_owned_account(db: Session, fields: dict, user: User) -> None:
    """validate_write hook for rows that reference an account: the account must belong to the
    current user. Another owner's account is reported as missing, like any other owned row."""
    account_id = fields.get("account_id")
    if account_id is None:
        return
    if scoped(db, Account, user).filter(Account.id == account_id).first() is None:
        raise HTTPException(status_code=404, detail="Account not found")


def require_broker_account(db: Session, user: User, account_id: int, *, read_only: bool = False) -> Account:
    """The user's account, which must be one a broker's file can be imported into. `read_only` also
    accepts another household member's shared account (#205), for routes that only read it."""
    query = readable(db, Account, user) if read_only else scoped(db, Account, user)
    account = query.filter(Account.id == account_id).first()
    if account is None:
        raise HTTPException(status_code=404, detail="Account not found")
    if account.type not in BROKER_ACCOUNT_TYPES:
        raise HTTPException(
            status_code=422, detail="Broker files can only be imported into a PEA, brokerage, PER or crypto account."
        )
    return account
