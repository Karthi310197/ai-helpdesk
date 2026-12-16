import time

from fastapi import HTTPException

_windows: dict[tuple[str, int | str], list[float]] = {}


def check_rate_limit(bucket: str, key: int | str, limit: int, detail: str) -> None:
    """Allow at most `limit` calls per minute for each (bucket, key).
    In memory, so it resets on restart and is per server process. Fine for one server."""
    now = time.monotonic()
    if len(_windows) > 10_000:  # forget old entries so random keys can't grow this forever
        for stale in [k for k, v in _windows.items() if not v or now - v[-1] >= 60]:
            del _windows[stale]
    ident = (bucket, key)
    window = [t for t in _windows.get(ident, []) if now - t < 60]
    if len(window) >= limit:
        _windows[ident] = window
        raise HTTPException(status_code=429, detail=detail)
    window.append(now)
    _windows[ident] = window


def reset_rate_limits() -> None:
    _windows.clear()
