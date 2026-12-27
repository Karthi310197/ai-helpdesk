from datetime import datetime, timedelta, timezone

from jose import JWTError, jwt
from passlib.context import CryptContext

from app.core.config import settings

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
_dummy_hash: str | None = None


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain: str, hashed: str) -> bool:
    try:
        return pwd_context.verify(plain, hashed)
    except ValueError:  # e.g. a password longer than bcrypt accepts: simply not a match
        return False


def burn_password_time(plain: str) -> None:
    """Spend about as long as a real check, so response time doesn't reveal whether an email exists."""
    global _dummy_hash
    if _dummy_hash is None:
        _dummy_hash = pwd_context.hash("not-a-real-password")
    verify_password(plain, _dummy_hash)


def create_access_token(user_id: int, version: int = 0) -> str:
    expire = datetime.now(timezone.utc) + timedelta(minutes=settings.access_token_expire_minutes)
    payload = {"sub": str(user_id), "ver": version, "exp": expire}
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> dict | None:
    try:
        return jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    except JWTError:
        return None
