import hashlib
import logging
import secrets
from urllib.parse import urlencode

import httpx
import jwt
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import household as households
from app.core import oidc
from app.core.config import get_settings
from app.core.database import get_db
from app.core.ownership import adopt_single_owner_data
from app.core.rate_limit import auth_rate_limit, limiter
from app.core.security import create_access_token, hash_password, verify_password
from app.core.users import User, configured_owner_username, get_or_create_user, get_user
from app.modules.auth.schemas.auth import AuthStatus, LoginRequest, TokenResponse

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["auth"])

_DUMMY_PASSWORD_HASH = hash_password(secrets.token_hex(32))


@router.get("/status", response_model=AuthStatus)
def auth_status():
    settings = get_settings()
    return AuthStatus(
        auth_enabled=settings.auth_enabled,
        password_enabled=settings.password_enabled,
        oidc_enabled=settings.oidc_enabled,
        oidc_display_name=settings.oidc_display_name if settings.oidc_enabled else None,
    )


@router.post("/login", response_model=TokenResponse)
@limiter.limit(auth_rate_limit)
def login(request: Request, payload: LoginRequest, db: Session = Depends(get_db)):
    if not get_settings().password_enabled:
        raise HTTPException(status_code=404, detail="Password login is not enabled on this instance")

    user = db.query(User).filter(User.username == payload.username).first()
    password_hash = user.password_hash if user and user.password_hash else _DUMMY_PASSWORD_HASH
    password_ok = verify_password(payload.password, password_hash)
    if user is None or not password_ok:
        raise HTTPException(status_code=401, detail="Invalid username or password")

    return TokenResponse(access_token=create_access_token(user.username))


@router.get("/oidc/login")
async def oidc_login(
    redirect_uri: str = Query(...),
    invite: str | None = Query(None, description="A household invite token, to join while signing in"),
    db: Session = Depends(get_db),
):
    settings = get_settings()
    if not settings.oidc_enabled:
        raise HTTPException(status_code=404, detail="OIDC login is not enabled on this instance")
    if not oidc.is_allowed_redirect_uri(redirect_uri, settings.cors_origins):
        raise HTTPException(status_code=400, detail="redirect_uri is not allowed")
    invite_id = None
    if invite is not None:
        found = households.find_pending_invite(db, invite)
        if found is None:
            return RedirectResponse(oidc.build_client_redirect(redirect_uri, error="invite_invalid"))
        invite_id = found.id

    try:
        discovery = await oidc.get_discovery_document(settings.oidc_issuer)
    except httpx.HTTPError as exc:
        logger.warning("OIDC discovery failed: %s", exc)
        return RedirectResponse(oidc.build_client_redirect(redirect_uri, error="discovery_failed"))

    code_verifier, code_challenge = oidc.generate_pkce_pair()
    nonce = secrets.token_urlsafe(32)
    state = oidc.build_state_token(redirect_uri, code_verifier, nonce, invite_id)

    params = {
        "response_type": "code",
        "client_id": settings.oidc_client_id,
        "redirect_uri": settings.oidc_redirect_uri,
        "scope": settings.oidc_scopes,
        "state": state,
        "nonce": nonce,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
    }
    return RedirectResponse(f"{discovery['authorization_endpoint']}?{urlencode(params)}")


@router.get("/oidc/callback")
@limiter.limit(auth_rate_limit)
async def oidc_callback(
    request: Request,
    code: str = Query(...),
    state: str = Query(...),
    db: Session = Depends(get_db),
):
    settings = get_settings()
    if not settings.oidc_enabled:
        raise HTTPException(status_code=404, detail="OIDC login is not enabled on this instance")

    claims = oidc.read_state_token(state)
    if claims is None:
        raise HTTPException(status_code=400, detail="Invalid or expired login attempt")

    app_redirect_uri = claims["redirect_uri"]

    def error_redirect(error: str) -> RedirectResponse:
        return RedirectResponse(oidc.build_client_redirect(app_redirect_uri, error=error))

    try:
        discovery = await oidc.get_discovery_document(settings.oidc_issuer)
    except httpx.HTTPError as exc:
        logger.warning("OIDC discovery failed: %s", exc)
        return error_redirect("discovery_failed")

    token_response = await oidc.get_http_client().post(
        discovery["token_endpoint"],
        data={
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": settings.oidc_redirect_uri,
            "client_id": settings.oidc_client_id,
            "client_secret": settings.oidc_client_secret,
            "code_verifier": claims["code_verifier"],
        },
    )
    if token_response.status_code != 200:
        logger.warning("OIDC token exchange failed: %s", token_response.text)
        return error_redirect("token_exchange_failed")

    id_token = token_response.json().get("id_token")
    if not id_token:
        return error_redirect("missing_id_token")

    jwks_client = oidc.get_jwks_client(discovery["jwks_uri"])
    try:
        signing_key = jwks_client.get_signing_key_from_jwt(id_token)
        id_claims = jwt.decode(
            id_token,
            signing_key.key,
            algorithms=["RS256", "ES256"],
            audience=settings.oidc_client_id,
            issuer=settings.oidc_issuer,
        )
    except jwt.PyJWTError as exc:
        logger.warning("OIDC id_token verification failed: %s", exc)
        return error_redirect("invalid_id_token")

    if id_claims.get("nonce") != claims["nonce"]:
        return error_redirect("nonce_mismatch")

    user = oidc_user(db, settings, claims.get("invite_id"), id_claims)
    if isinstance(user, str):
        return error_redirect(user)

    access_token = create_access_token(user.username)
    return RedirectResponse(oidc.build_client_redirect(app_redirect_uri, token=access_token))


def oidc_user(db: Session, settings, invite_id: int | None, id_claims: dict) -> User | str:
    """Who a verified OIDC identity logs in as, or the error to send back:
    - an identity already bound to a user logs in as that user;
    - an unbound one with an invite becomes a new member of the invite's household;
    - an unbound one without an invite is bound to the configured owner, if the owner has none yet
      and no household exists (their first OIDC login, which keeps a single-user instance working as
      before);
    - any other identity needs an invite."""
    subject = id_claims.get("sub")
    if not subject:
        return "invalid_id_token"
    user = db.query(User).filter(User.oidc_subject == subject).first()
    if user is not None:
        return user
    if invite_id is not None:
        return _join_with_oidc(db, invite_id, subject, id_claims) or "invite_invalid"
    return _bind_owner(db, settings, subject) or "not_invited"


def _join_with_oidc(db: Session, invite_id: int, subject: str, id_claims: dict) -> User | None:
    """A new member for this OIDC identity, in the invite's household; None when the invite expired,
    was revoked or was used since the login started."""
    invite = households.pending_invite(db, invite_id)
    if invite is None:
        return None
    # Never shown (the display name is): it only has to be unique and stable.
    username = "oidc-" + hashlib.sha256(subject.encode()).hexdigest()[:32]
    name = id_claims.get("name") or id_claims.get("preferred_username") or id_claims.get("email")
    user = User(username=username, oidc_subject=subject, display_name=str(name)[:100] if name else None)
    db.add(user)
    try:
        db.flush()
        households.redeem_invite(db, invite, user)
        db.commit()
    except (HTTPException, IntegrityError):
        db.rollback()
        return None
    return user


def _bind_owner(db: Session, settings, subject: str) -> User | None:
    """The configured owner, for the first OIDC identity to log in without an invite: that identity
    is bound to them. Any other identity needs an invite (None). Once a household exists, nothing is
    bound without an invite any more: a member's own identity could otherwise take the owner's place.
    The owner then signs in with SSO before inviting anyone, or joins through an invite."""
    if households.household_exists(db):
        return None
    username = configured_owner_username(settings)
    owner = get_user(db, username)
    if owner is not None and owner.oidc_subject is not None:
        return None
    if owner is None:
        # First login of the OIDC owner: create the account and take over the instance's
        # existing data, as startup does for the other auth modes.
        owner = get_or_create_user(db, username)
        adopt_single_owner_data(db, owner)
    owner.oidc_subject = subject
    db.commit()
    return owner
