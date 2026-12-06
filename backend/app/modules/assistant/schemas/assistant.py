from datetime import date as DateValue
from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.modules.assistant.models import (
    ActivityKind,
    MessageRole,
    ProposalKind,
    ProviderKind,
)


class ReadPermissions(BaseModel):
    """What it can read. Each switch opens the tools that read that data."""

    transactions: bool = Field(True, description="Transactions & payees; also allows proposing categories")
    accounts: bool = Field(True, description="Accounts & valuations")
    envelopes: bool = True
    liabilities: bool = True
    notes: bool = Field(False, description="Your notes on transactions")


class Extras(BaseModel):
    """What it adds to the other apps."""

    category_suggestions: bool = Field(True, description="Cash flow, for transactions no rule matched")
    monthly_recap: bool = Field(True, description="Pulse")
    payee_cleanup: bool = Field(False, description="Cash flow")


class SettingsRead(BaseModel):
    configured: bool = Field(description="False until the first save; the other fields are then the defaults")
    provider: ProviderKind
    model: str
    base_url: str | None
    has_api_key: bool
    is_cloud: bool
    encryption_available: bool = Field(description="False: ASSISTANT_ENCRYPTION_KEY isn't set, no API key can be stored")
    reads: ReadPermissions
    extras: Extras


class SettingsUpdate(BaseModel):
    provider: ProviderKind
    model: str = Field(min_length=1, max_length=200)
    base_url: str | None = Field(None, max_length=500, pattern=r"^https?://")
    api_key: str | None = Field(None, max_length=500, description="Null keeps the stored key; empty removes it")
    reads: ReadPermissions | None = Field(None, description="Null keeps the current switches")
    extras: Extras | None = Field(None, description="Null keeps the current switches")
    acknowledged_outbound: bool = Field(
        False, description="Required for a cloud provider: the user has seen what it receives (GET /assistant/privacy)"
    )


class ConnectionTest(BaseModel):
    ok: bool
    error: str | None = None


class OutboundDataRead(BaseModel):
    source: str
    fields: list[str]
    scope: str | None = Field(description="The read switch that allows it (see ReadPermissions); null: always sent")


class Privacy(BaseModel):
    """What a provider can receive: `sent` entries whose scope is switched off are not sent.
    Ollama runs on your own machine or network; the others are third parties."""

    provider: ProviderKind
    is_cloud: bool
    sent: list[OutboundDataRead]
    never_sent: list[str]


class ToolUseRead(BaseModel):
    name: str
    arguments: dict[str, Any]
    subject: str | None = Field(None, description="What the figures are about: a category, an account, a loan...")
    period_from: DateValue | None
    period_to: DateValue | None


class ProposalRead(BaseModel):
    """A category proposed for an uncategorized transaction, to review in Cash flow. The figures
    are Croesus's: the category's spending that month, now and once the transaction is in it."""

    kind: Literal["category"]
    transaction_id: int
    category_id: int
    category: str
    payee: str
    date: DateValue
    amount: Decimal
    currency: str
    month: DateValue
    month_spent: Decimal
    month_spent_after: Decimal


class MessageRead(BaseModel):
    id: int
    role: MessageRole
    content: str
    tools: list[ToolUseRead] = Field(description="An answer's tools, in call order: where its figures come from")
    proposals: list[ProposalRead] = Field(description="What an answer proposes; nothing is applied")
    created_at: datetime


class ConversationRead(BaseModel):
    id: int
    title: str
    question_count: int
    created_at: datetime
    updated_at: datetime


class ConversationDetail(ConversationRead):
    messages: list[MessageRead]


class Question(BaseModel):
    message: str = Field(min_length=1, max_length=4000)


class ActivityRead(BaseModel):
    id: int
    kind: ActivityKind
    provider: ProviderKind
    model: str
    tools: list[str]
    ok: bool
    error: str | None
    created_at: datetime


class CategorySuggestionsRequest(BaseModel):
    transaction_ids: list[int] | None = Field(
        None, max_length=30, description="Left out: the newest uncategorized transactions"
    )


class CategorySuggestionRead(BaseModel):
    transaction_id: int
    category_id: int
    rule_contains: str | None = Field(description="Text for a 'contains' rule; null when no rule is suggested")


class PayeeSuggestionRead(BaseModel):
    payee_id: int
    current_name: str
    name: str


class RecapRequest(BaseModel):
    month: DateValue | None = Field(None, description="Any day of the month; the previous month when left out")
    language: str | None = Field(None, pattern=r"^[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})?$", description="e.g. fr, en-GB")


class RecapRead(BaseModel):
    month: DateValue
    text: str
    figures: dict[str, Any] = Field(description="The figures Croesus computed and the text was written from")
    created_at: datetime


class ConfirmationCreate(BaseModel):
    """Proposals the user just accepted, reported by the app where they did it."""

    kind: ProposalKind
    count: int = Field(1, ge=1, le=500)


class ActivitySummary(BaseModel):
    proposals_confirmed_this_month: int
