import logging
from contextlib import asynccontextmanager
from datetime import UTC, datetime

from apscheduler.schedulers.background import BackgroundScheduler
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from starlette.middleware.base import BaseHTTPMiddleware

from app.core import oidc
from app.core.config import DEFAULT_JWT_SECRET, get_settings
from app.core.database import SessionLocal
from app.core.ownership import adopt_single_owner_data
from app.core.rate_limit import limiter
from app.core.security import decode_access_token, hash_password
from app.core.users import (
    LOCAL_USERNAME,
    User,
    configured_owner_username,
    get_or_create_user,
    get_user,
)
from app.modules.assistant.manifest import MANIFESTS as ASSISTANT_APPS
from app.modules.assistant.pulse import register_pulse as register_assistant_pulse
from app.modules.assistant.routes import assistant
from app.modules.auth.routes import auth, household
from app.modules.budget.manifest import MANIFESTS as BUDGET_APPS
from app.modules.budget.notifications import (
    register_notifications as register_envelopes_notifications,
)
from app.modules.budget.pulse import register_pulse as register_envelopes_pulse
from app.modules.budget.routes import envelopes
from app.modules.budget.routes import left_to_spend as budget_left_to_spend
from app.modules.cashflow.handlers import (
    register_handlers as register_cashflow_handlers,
)
from app.modules.cashflow.manifest import MANIFESTS as CASHFLOW_APPS
from app.modules.cashflow.pulse import register_pulse as register_cashflow_pulse
from app.modules.cashflow.routes import allocations as cashflow_allocations
from app.modules.cashflow.routes import categories as cashflow_categories
from app.modules.cashflow.routes import imports as cashflow_imports
from app.modules.cashflow.routes import payees as cashflow_payees
from app.modules.cashflow.routes import recurring as cashflow_recurring
from app.modules.cashflow.routes import stats as cashflow_stats
from app.modules.cashflow.routes import transactions as cashflow_transactions
from app.modules.dashboard.manifest import MANIFESTS as DASHBOARD_APPS
from app.modules.dashboard.routes import dashboard_layout
from app.modules.export import routes as export
from app.modules.insights import routes as insights
from app.modules.insights.manifest import MANIFESTS as INSIGHTS_APPS
from app.modules.insights.pulse import register_pulse as register_insights_pulse
from app.modules.pulse.manifest import MANIFESTS as PULSE_APPS
from app.modules.pulse.routes import pulse
from app.modules.system.routes import version
from app.modules.wealth.manifest import MANIFESTS as WEALTH_APPS
from app.modules.wealth.notifications import (
    register_notifications as register_accounts_notifications,
)
from app.modules.wealth.pulse import register_pulse as register_accounts_pulse
from app.modules.wealth.routes import (
    accounts,
    assets,
    dashboard,
    derived_holdings,
    fx,
    liabilities,
    operation_imports,
    position_imports,
    valuation_imports,
    valuations,
)
from app.modules.wealth.services.pricing import refresh_all_asset_prices
from app.platform import notification_routes
from app.platform import routes as apps
from app.platform.apps import register_apps
from app.platform.email_notifications import EmailSender
from app.platform.notifications import (
    register_sender,
    registered_senders,
    run_notifications,
)

logger = logging.getLogger(__name__)

settings = get_settings()

PUBLIC_PATHS = {
    "/health",
    "/auth/status",
    "/auth/login",
    "/auth/oidc/login",
    "/auth/oidc/callback",
    # Invite links (#204): the invitee has no login yet.
    "/household/invites/preview",
    "/household/join",
}


def _check_jwt_secret() -> None:
    if settings.auth_enabled and settings.jwt_secret == DEFAULT_JWT_SECRET:
        raise RuntimeError(
            "Auth is enabled (ADMIN_USERNAME/ADMIN_PASSWORD or OIDC_* is set) but JWT_SECRET was "
            "left at its default value — anyone could forge a valid login token. Set JWT_SECRET to "
            "a real random value before starting with auth enabled."
        )


def _seed_admin_user() -> None:
    """Create/update the single admin account from env vars on every startup.

    Lets a self-hosted deployer rotate the password by changing
    ADMIN_PASSWORD and restarting, with no separate admin CLI/flow.

    OIDC-only accounts aren't seeded here — they're created lazily on first
    successful OIDC login instead (see modules/auth/routes/auth.py).
    """
    if not settings.password_enabled:
        return

    db = SessionLocal()
    try:
        user = db.query(User).filter(User.username == settings.admin_username).first()
        password_hash = hash_password(settings.admin_password)
        if user is None:
            db.add(User(username=settings.admin_username, password_hash=password_hash))
        else:
            if user.password_hash is None:
                logger.warning(
                    "Attaching a password to existing OIDC-only account %r — "
                    "it can now log in via both password and OIDC.",
                    user.username,
                )
            user.password_hash = password_hash
        db.commit()
    finally:
        db.close()


def _adopt_existing_data() -> None:
    """Keep a single-owner instance's data visible after its auth configuration changes (see
    adopt_single_owner_data). The OIDC-only owner may not exist until its first login; the
    OIDC callback runs the same adoption when it creates that user."""
    db = SessionLocal()
    try:
        username = configured_owner_username(settings)
        owner = get_or_create_user(db, username) if username == LOCAL_USERNAME else get_user(db, username)
        if owner is not None:
            adopt_single_owner_data(db, owner)
    finally:
        db.close()


def _refresh_asset_prices_job() -> None:
    db = SessionLocal()
    try:
        result = refresh_all_asset_prices(db)
        logger.info(
            "Price refresh: %d updated, %d failed, %d with no symbol",
            len(result.updated),
            len(result.failed),
            result.skipped_no_symbol,
        )
    except Exception:
        logger.exception("Scheduled price refresh failed")
    finally:
        db.close()


def _notifications_job() -> None:
    db = SessionLocal()
    try:
        # The instance's local time, naive: the weekly slot is in it.
        sent = run_notifications(db, datetime.now(UTC).astimezone().replace(tzinfo=None))
        if sent:
            logger.info("Notifications: %d sent", len(sent))
    except Exception:
        logger.exception("Scheduled notifications failed")
    finally:
        db.close()


scheduler = BackgroundScheduler()


@asynccontextmanager
async def lifespan(app: FastAPI):
    _check_jwt_secret()
    _seed_admin_user()
    _adopt_existing_data()
    if settings.price_refresh_enabled:
        scheduler.add_job(
            _refresh_asset_prices_job,
            "interval",
            minutes=settings.price_refresh_interval_minutes,
            next_run_time=datetime.now(UTC),
        )
    # Hourly, once a channel can send (#178); until then there's nothing to run.
    if registered_senders():
        scheduler.add_job(_notifications_job, "interval", hours=1, next_run_time=datetime.now(UTC))
    if scheduler.get_jobs():
        scheduler.start()
    yield
    if scheduler.running:
        scheduler.shutdown(wait=False)
    await oidc.aclose_http_client()


app = FastAPI(title="Croesus API", version="0.1.0", lifespan=lifespan)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)


async def require_auth(request: Request, call_next):
    if (
        not settings.auth_enabled
        or request.method == "OPTIONS"
        or request.url.path in PUBLIC_PATHS
    ):
        return await call_next(request)

    authorization = request.headers.get("Authorization", "")
    scheme, _, token = authorization.partition(" ")
    username = decode_access_token(token) if scheme.lower() == "bearer" else None
    if username is None:
        return JSONResponse(status_code=401, content={"detail": "Not authenticated"})

    return await call_next(request)


# Added before CORSMiddleware so CORS ends up as the outermost middleware —
# otherwise a 401 short-circuit here would skip CORS headers entirely and
# browsers would surface a CORS error instead of the actual 401. Same reasoning applies to
# SlowAPIMiddleware below: a 429 should still carry CORS headers.
app.add_middleware(BaseHTTPMiddleware, dispatch=require_auth)

# Required for @limiter.limit(...) (see app/modules/auth/routes/auth.py) to attach rate-limit headers and
# be caught by the RateLimitExceeded handler registered above.
app.add_middleware(SlowAPIMiddleware)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(household.router)
app.include_router(accounts.router)
app.include_router(valuations.router)
app.include_router(assets.router)
app.include_router(position_imports.router)
app.include_router(operation_imports.router)
app.include_router(position_imports.all_accounts_router)
app.include_router(operation_imports.all_accounts_router)
app.include_router(valuation_imports.router)
app.include_router(export.router)
app.include_router(derived_holdings.router)
app.include_router(liabilities.router)
app.include_router(envelopes.router)
app.include_router(budget_left_to_spend.router)
app.include_router(dashboard.router)
app.include_router(dashboard_layout.router)
app.include_router(fx.router)
app.include_router(version.router)
app.include_router(apps.router)
app.include_router(notification_routes.router)
app.include_router(cashflow_transactions.router)
app.include_router(cashflow_imports.router)
app.include_router(cashflow_categories.router)
app.include_router(cashflow_payees.router)
app.include_router(cashflow_allocations.router)
app.include_router(cashflow_recurring.router)
app.include_router(cashflow_stats.router)
app.include_router(pulse.router)
app.include_router(assistant.router)
app.include_router(insights.router)

register_apps(*PULSE_APPS, *DASHBOARD_APPS, *WEALTH_APPS, *CASHFLOW_APPS, *BUDGET_APPS, *INSIGHTS_APPS, *ASSISTANT_APPS)
register_cashflow_handlers()
# Pulse lists items in this order within each level.
register_cashflow_pulse()
register_envelopes_pulse()
register_accounts_pulse()
register_insights_pulse()
register_assistant_pulse()
register_envelopes_notifications()
register_accounts_notifications()
# E-mail once the admin configured SMTP (#178); the desktop sidecar switches it off (desktop_main.py).
if settings.smtp_enabled:
    register_sender(EmailSender(settings))


@app.get("/health")
def health():
    return {"status": "ok"}
