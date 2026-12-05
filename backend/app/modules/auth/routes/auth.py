import logging
import secrets
from urllib.parse import urlencode

import httpx
import jwt
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import oidc
from app.core.config import get_settings
from app.core.database import get_db
from app.core.rate_limit import auth_rate_limit, limiter
from app.core.security import create_access_token, hash_password, verify_password
from app.modules.auth.models.user import User
from app.modules.auth.schemas.auth import AuthStatus, LoginRequest, TokenResponse

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["auth"])

# Deployments with no ADMIN_USERNAME configured still need a single account
# row for OIDC-only logins to mint tokens against.
_SSO_ONLY_USERNAME = "sso"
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
async def oidc_login(redirect_uri: str = Query(...)):
    settings = get_settings()
    if not settings.oidc_enabled:
        raise HTTPException(status_code=404, detail="OIDC login is not enabled on this instance")
    if not oidc.is_allowed_redirect_uri(redirect_uri, settings.cors_origins):
        raise HTTPException(status_code=400, detail="redirect_uri is not allowed")

    try:
        discovery = await oidc.get_discovery_document(settings.oidc_issuer)
    except httpx.HTTPError as exc:
        logger.warning("OIDC discovery failed: %s", exc)
        return RedirectResponse(oidc.build_client_redirect(redirect_uri, error="discovery_failed"))

    code_verifier, code_challenge = oidc.generate_pkce_pair()
    nonce = secrets.token_urlsafe(32)
    state = oidc.build_state_token(redirect_uri, code_verifier, nonce)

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

    username = settings.admin_username or _SSO_ONLY_USERNAME
    user = db.query(User).filter(User.username == username).first()
    if user is None:
        user = User(username=username, password_hash=None)
        db.add(user)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            user = db.query(User).filter(User.username == username).first()

    access_token = create_access_token(user.username)
    return RedirectResponse(oidc.build_client_redirect(app_redirect_uri, token=access_token))
