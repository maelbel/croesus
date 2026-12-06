"""Provider API keys, encrypted at rest with ASSISTANT_ENCRYPTION_KEY."""

from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException

from app.core.config import get_settings


def encryption_available() -> bool:
    return get_settings().assistant_encryption_key is not None


def _fernet() -> Fernet:
    key = get_settings().assistant_encryption_key
    if key is None:
        raise HTTPException(
            status_code=422,
            detail="Set ASSISTANT_ENCRYPTION_KEY on the server to store an API key",
        )
    return Fernet(key.encode())


def encrypt(api_key: str) -> str:
    return _fernet().encrypt(api_key.encode()).decode()


def decrypt(token: str) -> str:
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken as error:
        raise HTTPException(
            status_code=422,
            detail="The stored API key can't be read (ASSISTANT_ENCRYPTION_KEY changed?): enter it again",
        ) from error
