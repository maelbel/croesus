"""The user's Assistant settings: which provider, and what it may do."""

from dataclasses import dataclass

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.modules.assistant.models import AssistantSettings, ProviderKind
from app.modules.assistant.services.privacy import Scope
from app.modules.assistant.services.providers import (
    DEFAULT_BASE_URLS,
    DEFAULT_MODELS,
    ProviderConfig,
)
from app.modules.assistant.services.secrets import decrypt, encrypt

READ_SCOPES = {
    "read_transactions": Scope.TRANSACTIONS,
    "read_accounts": Scope.ACCOUNTS,
    "read_envelopes": Scope.ENVELOPES,
    "read_liabilities": Scope.LIABILITIES,
    "read_notes": Scope.NOTES,
}
EXTRAS = ("suggest_categories", "write_recap", "clean_payees")
PERMISSIONS = (*READ_SCOPES, *EXTRAS)


@dataclass(frozen=True)
class SettingsChange:
    provider: ProviderKind
    model: str
    base_url: str | None
    api_key: str | None  # None: keep the stored one; "": remove it
    permissions: dict[str, bool]
    # A cloud provider is saved only once the user has seen what it will receive.
    acknowledged_outbound: bool


def settings_of(db: Session, user_id: int) -> AssistantSettings | None:
    return db.query(AssistantSettings).filter(AssistantSettings.user_id == user_id).one_or_none()


def require_settings(db: Session, user_id: int) -> AssistantSettings:
    row = settings_of(db, user_id)
    if row is None:
        raise HTTPException(status_code=409, detail="Set up a provider in Settings › Assistant first")
    return row


def scopes_of(row: AssistantSettings) -> frozenset[Scope]:
    return frozenset(scope for permission, scope in READ_SCOPES.items() if getattr(row, permission))


def require_permission(row: AssistantSettings, *permissions: str) -> None:
    if not all(getattr(row, permission) for permission in permissions):
        raise HTTPException(status_code=403, detail="This is turned off in Settings › Assistant")


def default_settings() -> AssistantSettings:
    """What the settings screen starts from before the first save (not stored)."""
    return AssistantSettings(
        provider=ProviderKind.OLLAMA,
        base_url=DEFAULT_BASE_URLS[ProviderKind.OLLAMA],
        model=DEFAULT_MODELS[ProviderKind.OLLAMA],
        **{permission: _column_default(permission) for permission in PERMISSIONS},
    )


def _column_default(permission: str) -> bool:
    return AssistantSettings.__table__.columns[permission].default.arg


def _check(change: SettingsChange) -> None:
    if change.provider.is_cloud and not change.acknowledged_outbound:
        raise HTTPException(
            status_code=422,
            detail="A cloud provider receives data from Croesus: review what's sent, then confirm",
        )
    if change.provider is ProviderKind.OPENAI_COMPATIBLE and not change.base_url:
        raise HTTPException(status_code=422, detail="An OpenAI-compatible provider needs a base URL")


def save_settings(db: Session, user_id: int, change: SettingsChange) -> AssistantSettings:
    _check(change)
    row = settings_of(db, user_id)
    if row is None:
        row = AssistantSettings(user_id=user_id)
        db.add(row)
    provider_changed = row.provider is not None and row.provider != change.provider
    row.provider = change.provider
    row.model = change.model
    row.base_url = change.base_url or None
    if change.api_key is not None:
        row.api_key_encrypted = encrypt(change.api_key) if change.api_key else None
    elif provider_changed:
        row.api_key_encrypted = None  # one provider's key is never sent to another
    for permission in PERMISSIONS:
        current = getattr(row, permission)
        setattr(row, permission, change.permissions.get(permission, _column_default(permission) if current is None else current))
    db.commit()
    db.refresh(row)
    return row


def provider_config(row: AssistantSettings) -> ProviderConfig:
    api_key = decrypt(row.api_key_encrypted) if row.api_key_encrypted else None
    return ProviderConfig(row.provider, row.model, row.base_url, api_key)


def trial_config(db: Session, user_id: int, change: SettingsChange) -> ProviderConfig:
    """The connection to test, before saving: the stored key is reused only for the same provider."""
    _check(change)
    api_key = change.api_key or None
    stored = settings_of(db, user_id)
    if change.api_key is None and stored and stored.provider == change.provider and stored.api_key_encrypted:
        api_key = decrypt(stored.api_key_encrypted)
    return ProviderConfig(change.provider, change.model, change.base_url or None, api_key)
