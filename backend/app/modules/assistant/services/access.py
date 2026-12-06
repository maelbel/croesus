"""The Assistant answers only for a user who turned it on: while it's off, every one of its
endpoints is refused before anything runs, so nothing is sent anywhere."""

from fastapi import Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.current_user import get_current_user
from app.core.database import get_db
from app.core.users import User
from app.platform.apps import disabled_app_ids

APP_ID = "assistant"


def assistant_user(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> User:
    if APP_ID in disabled_app_ids(db, user.id):
        raise HTTPException(status_code=403, detail="The Assistant is off: turn it on first")
    return user
