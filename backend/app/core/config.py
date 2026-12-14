from email.utils import parseaddr
from functools import lru_cache
from typing import Literal

from cryptography.fernet import Fernet
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_JWT_SECRET = "dev-insecure-secret-change-me"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./croesus.db"
    cors_origins: list[str] = [
        "http://localhost:5173",
        "tauri://localhost",
        "http://tauri.localhost",
    ]

    admin_username: str | None = None
    admin_password: str | None = None
    jwt_secret: str = DEFAULT_JWT_SECRET
    jwt_expires_minutes: int = 60
    # Per-client-IP throttle on /auth/login and /auth/oidc/callback (see app/core/rate_limit.py) —
    # brute-force protection for the single admin account. High enough that a real user
    # mistyping their password a few times, or the desktop app's OIDC redirect flow, is never
    # affected.
    rate_limit_auth_per_minute: int = 10

    oidc_issuer: str | None = None
    oidc_client_id: str | None = None
    oidc_client_secret: str | None = None
    # Must be this backend's own public URL + /auth/oidc/callback, registered
    # as the redirect URI in the IdP's client config.
    oidc_redirect_uri: str | None = None
    oidc_display_name: str = "SSO"
    oidc_scopes: str = "openid email profile"

    price_refresh_enabled: bool = True
    price_refresh_interval_minutes: int = 360
    # How long a fetched price is reused without hitting the external API
    # again — protects against two assets sharing a symbol, or a manual
    # refresh following closely after the scheduled one.
    price_cache_ttl_minutes: int = 5

    # Deployment-wide default for the consolidated net worth view when a
    # request doesn't explicitly pass ?currency=; each account/liability
    # still keeps its own currency regardless of this setting.
    reference_currency: str = "EUR"
    # Frankfurter (ECB rates) only updates ~once/day, so a long TTL is fine.
    fx_rate_cache_ttl_minutes: int = 720

    # Periodically checks GitHub for a newer Croesus release, surfaced as an "update available"
    # indicator in Settings -> About. Disable for an air-gapped self-hosted instance, or one that
    # just doesn't want the outbound call.
    update_check_enabled: bool = True
    # GitHub releases are infrequent, so a long TTL is fine.
    update_check_cache_ttl_minutes: int = 720

    # Encrypts the Assistant's provider API keys at rest (a Fernet key: 32 url-safe base64-encoded
    # bytes). Left unset, the Assistant still works with a provider that needs no key (Ollama),
    # but refuses to store one.
    assistant_encryption_key: str | None = None

    # E-mail notifications (#178, docs/design/notifications.md Decision 8). The channel is on once
    # both smtp_host and smtp_from are set; a self-hosted server only, never the desktop app.
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_security: Literal["starttls", "ssl", "none"] = "starttls"
    smtp_username: str | None = None
    smtp_password: str | None = None
    smtp_from: str | None = None

    @field_validator("smtp_from")
    @classmethod
    def _check_smtp_from(cls, value: str | None) -> str | None:
        if not value:
            return None
        if "@" not in parseaddr(value)[1]:
            raise ValueError('SMTP_FROM must be an e-mail address, e.g. "Croesus <croesus@example.com>"')
        return value

    @field_validator("assistant_encryption_key")
    @classmethod
    def _check_assistant_encryption_key(cls, value: str | None) -> str | None:
        if not value:
            return None
        try:
            Fernet(value.encode())
        except ValueError as error:
            raise ValueError(
                "ASSISTANT_ENCRYPTION_KEY must be a Fernet key (32 url-safe base64-encoded bytes), "
                'e.g. from: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"'
            ) from error
        return value

    @property
    def password_enabled(self) -> bool:
        return bool(self.admin_username and self.admin_password)

    @property
    def oidc_enabled(self) -> bool:
        return bool(
            self.oidc_issuer and self.oidc_client_id and self.oidc_client_secret and self.oidc_redirect_uri
        )

    @property
    def smtp_enabled(self) -> bool:
        return bool(self.smtp_host and self.smtp_from)

    @property
    def auth_enabled(self) -> bool:
        return self.password_enabled or self.oidc_enabled


@lru_cache
def get_settings() -> Settings:
    return Settings()
