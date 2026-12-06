import enum
from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, Enum, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.ownership import Owned
from app.modules.assistant.models.settings import ProviderKind


class ActivityKind(str, enum.Enum):
    TEST = "test"
    CHAT = "chat"
    CATEGORY_SUGGESTIONS = "category_suggestions"
    PAYEE_SUGGESTIONS = "payee_suggestions"
    MONTHLY_RECAP = "monthly_recap"


class Activity(Owned, Base):
    """One request sent to the provider: the activity log. Records what was asked for and which
    tools ran, never the data itself."""

    __tablename__ = "assistant_activity"

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[ActivityKind] = mapped_column(Enum(ActivityKind))
    provider: Mapped[ProviderKind] = mapped_column(Enum(ProviderKind))
    model: Mapped[str] = mapped_column(String(200))
    tools: Mapped[list] = mapped_column(JSON, default=list)  # tool names, in call order
    ok: Mapped[bool] = mapped_column(Boolean)
    error: Mapped[str | None] = mapped_column(Text, default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)



class ProposalKind(str, enum.Enum):
    CATEGORY = "category"
    RULE = "rule"
    PAYEE_NAME = "payee_name"


class ProposalConfirmation(Owned, Base):
    """Proposals the user accepted. The Assistant never applies one itself: the user does, in
    the app it belongs to, and that app's screen reports it here for the activity log."""

    __tablename__ = "assistant_confirmations"

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[ProposalKind] = mapped_column(Enum(ProposalKind))
    count: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)
