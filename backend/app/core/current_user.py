from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import decode_access_token
from app.core.users import LOCAL_USERNAME, User, get_or_create_user, get_user


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    """The user every data route acts for.

    With auth disabled, that's the implicit local user. With auth enabled, it's the user named
    by the bearer token. The require_auth middleware has already rejected requests without a
    valid token; this also covers a token whose user no longer exists.
    """
    if not get_settings().auth_enabled:
        return get_or_create_user(db, LOCAL_USERNAME)

    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    username = decode_access_token(token) if scheme.lower() == "bearer" else None
    user = get_user(db, username) if username else None
    if user is None:
        raise HTTPException(status_code=401, detail="Not authenticated")
    return user
