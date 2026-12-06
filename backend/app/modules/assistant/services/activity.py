"""Every request to the provider goes through `provider_call`, which writes it to the activity
log, success or failure."""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.modules.assistant.models import Activity, ActivityKind, ProposalConfirmation
from app.modules.assistant.services.providers import ProviderConfig, ProviderError


@contextmanager
def provider_call(db: Session, user_id: int, kind: ActivityKind, config: ProviderConfig) -> Iterator[list[str]]:
    """Yields the list to append the names of the tools that ran to. A ProviderError is logged,
    committed, and turned into a 502."""
    tools: list[str] = []
    try:
        yield tools
    except ProviderError as error:
        db.rollback()
        db.add(Activity(user_id=user_id, kind=kind, provider=config.kind, model=config.model, tools=tools, ok=False, error=str(error)))
        db.commit()
        raise HTTPException(status_code=502, detail=str(error)) from error
    db.add(Activity(user_id=user_id, kind=kind, provider=config.kind, model=config.model, tools=tools, ok=True))


def recent_activity(db: Session, user_id: int, limit: int) -> list[Activity]:
    return (
        db.query(Activity)
        .filter(Activity.user_id == user_id)
        .order_by(Activity.created_at.desc(), Activity.id.desc())
        .limit(limit)
        .all()
    )


def confirmed_since(db: Session, user_id: int, since: datetime) -> int:
    """How many proposals the user accepted since then."""
    total = (
        db.query(func.sum(ProposalConfirmation.count))
        .filter(ProposalConfirmation.user_id == user_id, ProposalConfirmation.created_at >= since)
        .scalar()
    )
    return int(total or 0)
