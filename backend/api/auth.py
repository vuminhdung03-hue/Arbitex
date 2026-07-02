from collections import defaultdict
from time import monotonic

from fastapi import Header, HTTPException, Request

from backend.config import settings

_analyze_hits: dict[str, list[float]] = defaultdict(list)


def _expected_analysis_token() -> str:
    return settings.ANALYSIS_AUTH_TOKEN or settings.WS_AUTH_TOKEN


async def verify_api_token(
    x_auth_token: str | None = Header(None, alias="X-Auth-Token"),
) -> None:
    if not x_auth_token or x_auth_token != settings.WS_AUTH_TOKEN:
        raise HTTPException(status_code=401, detail="Unauthorized")


async def verify_analyze_request(
    request: Request,
    x_auth_token: str | None = Header(None, alias="X-Auth-Token"),
) -> None:
    expected = _expected_analysis_token()
    if not x_auth_token or x_auth_token != expected:
        raise HTTPException(status_code=401, detail="Unauthorized")

    limit = settings.ANALYZE_RATE_LIMIT
    if limit <= 0:
        return

    window = settings.ANALYZE_RATE_WINDOW_SECS
    client_ip = request.client.host if request.client else "unknown"
    now = monotonic()
    recent = [t for t in _analyze_hits[client_ip] if now - t < window]
    if len(recent) >= limit:
        raise HTTPException(status_code=429, detail="Too many analyze requests")
    recent.append(now)
    _analyze_hits[client_ip] = recent
