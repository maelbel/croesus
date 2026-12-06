from datetime import UTC, date, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.ownership import get_owned_or_404, scoped
from app.core.users import User
from app.modules.assistant.models import (
    Activity,
    ActivityKind,
    AssistantSettings,
    Conversation,
    Message,
    MessageRole,
    MonthlyRecap,
    ProposalConfirmation,
    ProviderKind,
)
from app.modules.assistant.schemas.assistant import (
    ActivityRead,
    ActivitySummary,
    CategorySuggestionRead,
    CategorySuggestionsRequest,
    ConfirmationCreate,
    ConnectionTest,
    ConversationDetail,
    ConversationRead,
    Extras,
    MessageRead,
    OutboundDataRead,
    PayeeSuggestionRead,
    Privacy,
    Question,
    ReadPermissions,
    RecapRead,
    RecapRequest,
    SettingsRead,
    SettingsUpdate,
)
from app.modules.assistant.services.access import assistant_user
from app.modules.assistant.services.activity import (
    confirmed_since,
    provider_call,
    recent_activity,
)
from app.modules.assistant.services.chat import answer
from app.modules.assistant.services.privacy import NEVER_SENT, OUTBOUND_DATA
from app.modules.assistant.services.providers import (
    ChatMessage,
    ProviderError,
    provider_for,
)
from app.modules.assistant.services.secrets import encryption_available
from app.modules.assistant.services.setup import (
    SettingsChange,
    default_settings,
    provider_config,
    require_permission,
    require_settings,
    save_settings,
    scopes_of,
    settings_of,
    trial_config,
)
from app.modules.assistant.services.suggestions import (
    suggest_categories,
    suggest_payee_names,
    transactions_to_categorize,
    write_recap,
)
from app.modules.cashflow.services.recurring import today
from app.modules.cashflow.services.stats import add_months, month_start

router = APIRouter(prefix="/assistant", tags=["assistant"], dependencies=[Depends(assistant_user)])

TITLE_LENGTH = 80

# The API's switch names -> the settings columns.
READ_COLUMNS = {
    "transactions": "read_transactions",
    "accounts": "read_accounts",
    "envelopes": "read_envelopes",
    "liabilities": "read_liabilities",
    "notes": "read_notes",
}
EXTRA_COLUMNS = {
    "category_suggestions": "suggest_categories",
    "monthly_recap": "write_recap",
    "payee_cleanup": "clean_payees",
}


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


# --- settings ------------------------------------------------------------------------------------


def _settings_read(row: AssistantSettings, configured: bool) -> SettingsRead:
    return SettingsRead(
        configured=configured,
        provider=row.provider,
        model=row.model,
        base_url=row.base_url,
        has_api_key=row.api_key_encrypted is not None,
        is_cloud=row.provider.is_cloud,
        encryption_available=encryption_available(),
        reads=ReadPermissions(**{name: getattr(row, column) for name, column in READ_COLUMNS.items()}),
        extras=Extras(**{name: getattr(row, column) for name, column in EXTRA_COLUMNS.items()}),
    )


def _change(payload: SettingsUpdate) -> SettingsChange:
    permissions = {}
    if payload.reads is not None:
        permissions |= {READ_COLUMNS[name]: on for name, on in payload.reads.model_dump().items()}
    if payload.extras is not None:
        permissions |= {EXTRA_COLUMNS[name]: on for name, on in payload.extras.model_dump().items()}
    return SettingsChange(
        provider=payload.provider,
        model=payload.model,
        base_url=payload.base_url,
        api_key=payload.api_key,
        permissions=permissions,
        acknowledged_outbound=payload.acknowledged_outbound,
    )


@router.get("/settings", response_model=SettingsRead)
def get_settings(db: Session = Depends(get_db), user: User = Depends(assistant_user)):
    row = settings_of(db, user.id)
    return _settings_read(row, True) if row else _settings_read(default_settings(), False)


@router.put("/settings", response_model=SettingsRead)
def update_settings(payload: SettingsUpdate, db: Session = Depends(get_db), user: User = Depends(assistant_user)):
    """Save the provider and what it may read and add. A cloud provider needs acknowledged_outbound."""
    return _settings_read(save_settings(db, user.id, _change(payload)), True)


@router.post("/settings/test", response_model=ConnectionTest)
def test_connection(payload: SettingsUpdate, db: Session = Depends(get_db), user: User = Depends(assistant_user)):
    """Send one tiny request with these settings (not saved), and say whether it worked."""
    config = trial_config(db, user.id, _change(payload))
    error = None
    try:
        provider_for(config).complete("Reply with OK.", [ChatMessage("user", "Connection test")], [])
    except ProviderError as failure:
        error = str(failure)
    db.add(
        Activity(user_id=user.id, kind=ActivityKind.TEST, provider=config.kind, model=config.model, tools=[], ok=error is None, error=error)
    )
    db.commit()
    return ConnectionTest(ok=error is None, error=error)


@router.get("/privacy", response_model=Privacy)
def get_privacy(provider: ProviderKind = Query(...)):
    """Everything this provider can receive, each with the read switch that allows it, and what
    it never receives. Shown before a provider is saved."""
    return Privacy(
        provider=provider,
        is_cloud=provider.is_cloud,
        sent=[
            OutboundDataRead(source=d.source, fields=list(d.fields), scope=d.scope.value if d.scope else None)
            for d in OUTBOUND_DATA
        ],
        never_sent=list(NEVER_SENT),
    )


# --- activity --------------------------------------------------------------------------------------


@router.get("/activity", response_model=list[ActivityRead])
def list_activity(
    limit: int = Query(50, ge=1, le=500), db: Session = Depends(get_db), user: User = Depends(assistant_user)
):
    """Every request sent to the provider, newest first."""
    return recent_activity(db, user.id, limit)


@router.get("/activity/summary", response_model=ActivitySummary)
def activity_summary(db: Session = Depends(get_db), user: User = Depends(assistant_user)):
    start = datetime.combine(month_start(today()), datetime.min.time())
    return ActivitySummary(proposals_confirmed_this_month=confirmed_since(db, user.id, start))


@router.post("/proposals/confirmed", status_code=204)
def proposals_confirmed(payload: ConfirmationCreate, db: Session = Depends(get_db), user: User = Depends(assistant_user)):
    """Record proposals the user accepted. The Assistant never applies them: the user does, in the
    app they belong to (e.g. categorizing in Cash flow), which then reports them here."""
    db.add(ProposalConfirmation(user_id=user.id, kind=payload.kind, count=payload.count, created_at=_now()))
    db.commit()
    return Response(status_code=204)


# --- conversations -----------------------------------------------------------------------------


def _messages(db: Session, conversation: Conversation) -> list[Message]:
    return (
        db.query(Message)
        .filter(Message.conversation_id == conversation.id)
        .order_by(Message.created_at, Message.id)
        .all()
    )


def _question_counts(db: Session, conversation_ids: list[int]) -> dict[int, int]:
    rows = (
        db.query(Message.conversation_id, func.count(Message.id))
        .filter(Message.conversation_id.in_(conversation_ids), Message.role == MessageRole.USER)
        .group_by(Message.conversation_id)
    )
    return dict(rows.all())


def _conversation_read(conversation: Conversation, question_count: int) -> ConversationRead:
    return ConversationRead(
        id=conversation.id,
        title=conversation.title,
        question_count=question_count,
        created_at=conversation.created_at,
        updated_at=conversation.updated_at,
    )


def _detail(db: Session, conversation: Conversation) -> ConversationDetail:
    messages = _messages(db, conversation)
    return ConversationDetail(
        **_conversation_read(conversation, sum(m.role is MessageRole.USER for m in messages)).model_dump(),
        messages=[MessageRead.model_validate(m, from_attributes=True) for m in messages],
    )


def _ask(db: Session, user: User, conversation: Conversation, question: str) -> Message:
    row = require_settings(db, user.id)
    config = provider_config(row)
    history = [(m.role, m.content) for m in _messages(db, conversation)]
    with provider_call(db, user.id, ActivityKind.CHAT, config) as tools_used:
        result = answer(db, user.id, provider_for(config), scopes_of(row), history, question, today(), tools_used)
    now = _now()
    db.add(
        Message(
            user_id=user.id,
            conversation_id=conversation.id,
            role=MessageRole.USER,
            content=question,
            tools=[],
            proposals=[],
            created_at=now,
        )
    )
    reply = Message(
        user_id=user.id,
        conversation_id=conversation.id,
        role=MessageRole.ASSISTANT,
        content=result.text,
        tools=result.tools,
        proposals=result.proposals,
        created_at=now,
    )
    db.add(reply)
    conversation.updated_at = now
    db.commit()
    db.refresh(reply)
    return reply


@router.get("/conversations", response_model=list[ConversationRead])
def list_conversations(db: Session = Depends(get_db), user: User = Depends(assistant_user)):
    """Newest activity first."""
    conversations = (
        scoped(db, Conversation, user).order_by(Conversation.updated_at.desc(), Conversation.id.desc()).all()
    )
    counts = _question_counts(db, [c.id for c in conversations])
    return [_conversation_read(c, counts.get(c.id, 0)) for c in conversations]


@router.post("/conversations", response_model=ConversationDetail, status_code=201)
def start_conversation(payload: Question, db: Session = Depends(get_db), user: User = Depends(assistant_user)):
    """Ask a first question; the conversation is kept only if the provider answers."""
    require_settings(db, user.id)
    conversation = Conversation(user_id=user.id, title=payload.message.strip()[:TITLE_LENGTH])
    db.add(conversation)
    db.flush()
    _ask(db, user, conversation, payload.message)
    return _detail(db, conversation)


@router.get("/conversations/{conversation_id}", response_model=ConversationDetail)
def get_conversation(conversation_id: int, db: Session = Depends(get_db), user: User = Depends(assistant_user)):
    return _detail(db, get_owned_or_404(db, Conversation, conversation_id, user, "Conversation"))


@router.post("/conversations/{conversation_id}/messages", response_model=MessageRead, status_code=201)
def ask(conversation_id: int, payload: Question, db: Session = Depends(get_db), user: User = Depends(assistant_user)):
    """Ask a follow-up question; returns the answer."""
    conversation = get_owned_or_404(db, Conversation, conversation_id, user, "Conversation")
    return _ask(db, user, conversation, payload.message)


@router.delete("/conversations/{conversation_id}", status_code=204)
def delete_conversation(conversation_id: int, db: Session = Depends(get_db), user: User = Depends(assistant_user)):
    conversation = get_owned_or_404(db, Conversation, conversation_id, user, "Conversation")
    db.query(Message).filter(Message.conversation_id == conversation.id).delete(synchronize_session=False)
    db.delete(conversation)
    db.commit()
    return Response(status_code=204)


# --- proposals for other apps ------------------------------------------------------------------


@router.post("/suggestions/categories", response_model=list[CategorySuggestionRead])
def category_suggestions(
    payload: CategorySuggestionsRequest, db: Session = Depends(get_db), user: User = Depends(assistant_user)
):
    """Categories (and maybe a rule) proposed for these transactions, or the inbox. Nothing is
    saved: accept one with the Cash flow endpoints, then report it to /assistant/proposals/confirmed."""
    row = require_settings(db, user.id)
    require_permission(row, "read_transactions", "suggest_categories")
    config = provider_config(row)
    transactions = transactions_to_categorize(db, user.id, payload.transaction_ids)
    with provider_call(db, user.id, ActivityKind.CATEGORY_SUGGESTIONS, config):
        suggestions = suggest_categories(db, user.id, provider_for(config), transactions)
    db.commit()
    return [CategorySuggestionRead(**s.__dict__) for s in suggestions]


@router.post("/suggestions/payees", response_model=list[PayeeSuggestionRead])
def payee_suggestions(db: Session = Depends(get_db), user: User = Depends(assistant_user)):
    """Cleaner names proposed for payees. Nothing is saved: rename with the Cash flow endpoints."""
    row = require_settings(db, user.id)
    require_permission(row, "read_transactions", "clean_payees")
    config = provider_config(row)
    with provider_call(db, user.id, ActivityKind.PAYEE_SUGGESTIONS, config):
        suggestions = suggest_payee_names(db, user.id, provider_for(config))
    db.commit()
    return [PayeeSuggestionRead(**s.__dict__) for s in suggestions]


def _recap_month(day: date | None) -> date:
    month = month_start(day) if day else add_months(month_start(today()), -1)
    if month > month_start(today()):
        raise HTTPException(status_code=422, detail="That month hasn't started yet")
    return month


@router.post("/recap", response_model=RecapRead)
def create_recap(payload: RecapRequest, db: Session = Depends(get_db), user: User = Depends(assistant_user)):
    """Write (or write again) a month's recap from the figures Croesus computes."""
    row = require_settings(db, user.id)
    require_permission(row, "read_transactions", "write_recap")
    config = provider_config(row)
    month = _recap_month(payload.month)
    with provider_call(db, user.id, ActivityKind.MONTHLY_RECAP, config):
        recap = write_recap(db, user.id, provider_for(config), month, payload.language)
    db.commit()
    return RecapRead.model_validate(recap, from_attributes=True)


@router.get("/recap", response_model=RecapRead)
def get_recap(
    month: date | None = Query(None, description="Any day of the month; the previous month when left out"),
    db: Session = Depends(get_db),
    user: User = Depends(assistant_user),
):
    recap = scoped(db, MonthlyRecap, user).filter(MonthlyRecap.month == _recap_month(month)).one_or_none()
    if recap is None:
        raise HTTPException(status_code=404, detail="No recap for that month yet")
    return RecapRead.model_validate(recap, from_attributes=True)
