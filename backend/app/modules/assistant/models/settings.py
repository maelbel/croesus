import enum
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Enum, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.ownership import Owned


class ProviderKind(str, enum.Enum):
    OLLAMA = "ollama"  # runs on your own machine or network: nothing leaves it
    OPENAI_COMPATIBLE = "openai_compatible"  # any server speaking the OpenAI Chat Completions API
    ANTHROPIC = "anthropic"

    @property
    def is_cloud(self) -> bool:
        """Whether data goes to a third party. An OpenAI-compatible server may be local, but
        Croesus can't tell, so it's treated as a cloud one."""
        return self is not ProviderKind.OLLAMA


class AssistantSettings(Owned, Base):
    """The provider the Assistant talks to, and what the user lets it do. One row per user;
    none until the first save."""

    __tablename__ = "assistant_settings"
    __table_args__ = (UniqueConstraint("user_id", name="uq_assistant_settings_user"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    provider: Mapped[ProviderKind] = mapped_column(Enum(ProviderKind))
    base_url: Mapped[str | None] = mapped_column(String(500), default=None)  # None: the provider's default
    model: Mapped[str] = mapped_column(String(200))
    # Fernet-encrypted with ASSISTANT_ENCRYPTION_KEY; never returned by the API.
    api_key_encrypted: Mapped[str | None] = mapped_column(Text, default=None)
    # What it can read: each scope opens its tools (see services/tools.py).
    read_transactions: Mapped[bool] = mapped_column(Boolean, default=True)  # and payees; can propose
    read_accounts: Mapped[bool] = mapped_column(Boolean, default=True)  # and valuations
    read_envelopes: Mapped[bool] = mapped_column(Boolean, default=True)
    read_liabilities: Mapped[bool] = mapped_column(Boolean, default=True)
    read_notes: Mapped[bool] = mapped_column(Boolean, default=False)  # the user's notes on transactions
    # What it adds to the other apps.
    suggest_categories: Mapped[bool] = mapped_column(Boolean, default=True)  # Cash flow
    write_recap: Mapped[bool] = mapped_column(Boolean, default=True)  # Pulse
    clean_payees: Mapped[bool] = mapped_column(Boolean, default=False)  # Cash flow
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
