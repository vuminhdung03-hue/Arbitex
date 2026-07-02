import asyncio
import logging
from decimal import Decimal, InvalidOperation

import httpx

from backend.config import settings
from backend.ingestion.normalizer import FetchResult, NormalizedMarket, detect_category, parse_market_timestamp

logger = logging.getLogger(__name__)

_PAGE_SIZE = 100
_MAX_RETRIES = 4


def request_headers() -> dict[str, str]:
    headers = {"Accept": "application/json"}
    if not settings.KALSHI_API_KEY_ID or not settings.KALSHI_PRIVATE_KEY_PATH:
        return headers

    from backend.ingestion.kalshi_auth import auth_headers, get_private_key

    private_key = get_private_key(settings.KALSHI_PRIVATE_KEY_PATH)
    if private_key is None:
        logger.warning(
            "[kalshi] auth skipped — could not load private key from %s",
            settings.KALSHI_PRIVATE_KEY_PATH,
        )
        return headers

    headers.update(auth_headers(settings.KALSHI_API_KEY_ID, private_key))
    return headers


async def _get_page(
    client: httpx.AsyncClient,
    params: dict[str, str | int],
) -> dict | None:
    for attempt in range(_MAX_RETRIES):
        try:
            response = await client.get("/trade-api/v2/markets", params=params)
            response.raise_for_status()
            return response.json()
        except httpx.TimeoutException:
            logger.error("[kalshi] timeout")
            return None
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 429 and attempt < _MAX_RETRIES - 1:
                await asyncio.sleep(2**attempt)
                continue
            if exc.response.status_code == 429:
                logger.error("[kalshi] HTTP 429: rate limited")
            else:
                logger.error("[kalshi] HTTP %s", exc.response.status_code)
            return None
        except Exception as exc:
            logger.error("[kalshi] Unexpected error: %s", exc)
            return None
    return None


def _yes_price_from_market(raw: dict) -> Decimal | None:
    try:
        bid = Decimal(str(raw.get("yes_bid_dollars") or "0"))
        ask = Decimal(str(raw.get("yes_ask_dollars") or "0"))
        if bid > 0 and ask > 0:
            return (bid + ask) / 2
        if bid > 0:
            return bid
        if ask > 0:
            return ask

        last = raw.get("last_price_dollars")
        if last is not None:
            last_price = Decimal(str(last))
            if last_price > 0:
                return last_price
    except (InvalidOperation, TypeError, ValueError):
        return None
    return None


def _normalize_market(raw: dict) -> NormalizedMarket | None:
    try:
        yes_price = _yes_price_from_market(raw)
        if yes_price is None:
            return None

        ticker = raw["ticker"]
        question = raw["title"]
        volume_raw = raw.get("volume_24h_fp") or raw.get("volume_fp") or "0"
        closes_at = (
            parse_market_timestamp(raw.get("close_time"))
            or parse_market_timestamp(raw.get("expected_expiration_time"))
            or parse_market_timestamp(raw.get("expiration_time"))
        )
        return NormalizedMarket(
            exchange="kalshi",
            external_id=ticker,
            slug=ticker.lower().replace("-", "_"),
            question=question,
            category=detect_category(question),
            yes_price=yes_price,
            no_price=(Decimal("1") - yes_price).quantize(Decimal("0.0001")),
            volume_24h=Decimal(str(volume_raw)),
            liquidity=Decimal(str(raw.get("liquidity_dollars") or "0")),
            is_active=True,
            closes_at=closes_at,
        )
    except (KeyError, InvalidOperation, TypeError, ValueError):
        return None


def _normalize_page(raw: dict) -> list[NormalizedMarket]:
    markets: list[NormalizedMarket] = []
    for item in raw.get("markets", []):
        normalized = _normalize_market(item)
        if normalized is not None:
            markets.append(normalized)
    return markets


async def fetch_kalshi_markets() -> FetchResult:
    markets: list[NormalizedMarket] = []
    cursor: str | None = None
    truncated = False

    async with httpx.AsyncClient(
        base_url=settings.KALSHI_API_BASE,
        timeout=httpx.Timeout(10.0, connect=5.0),
        headers=request_headers(),
    ) as client:
        while True:
            params: dict[str, str | int] = {
                "status": "open",
                "limit": _PAGE_SIZE,
                "mve_filter": "exclude",
            }
            if cursor:
                params["cursor"] = cursor

            payload = await _get_page(client, params)
            if payload is None:
                truncated = True
                break

            raw_markets = payload.get("markets", [])
            markets.extend(_normalize_page(payload))

            if not raw_markets or len(raw_markets) < _PAGE_SIZE:
                break

            cursor = payload.get("cursor")
            if not cursor:
                break
            await asyncio.sleep(0.15)

    return FetchResult(markets=markets, truncated=truncated)
