import hashlib
import hmac
import time


def sign(timestamp: str, body: bytes, secret: str) -> str:
    """HMAC-SHA256 over '<timestamp>.<body>'. The timestamp stops old requests being replayed."""
    message = timestamp.encode() + b"." + body
    return "sha256=" + hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()


def verify(
    timestamp: str | None,
    body: bytes,
    signature: str | None,
    secret: str,
    tolerance_seconds: int = 300,
) -> bool:
    if not timestamp or not signature or not secret:
        return False
    try:
        age = abs(time.time() - int(timestamp))
    except ValueError:
        return False
    if age > tolerance_seconds:
        return False
    return hmac.compare_digest(signature, sign(timestamp, body, secret))
