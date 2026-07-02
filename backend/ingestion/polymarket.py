import asyncio
import json
import logging
from decimal import Decimal, InvalidOperation

import httpx

from backend.config import settings
from backend.ingestion.normalizer import FetchResult, NormalizedMarket, detect_category, parse_market_timestamp

logger = logging.getLogger(__name__)

_PAGE_SIZE = 100
_MAX_RETRIES = 4


def _raw_items(raw: list | dict) -> list[dict]:
    if isinstance(raw, list):
        return raw
    return raw.get("markets", [])


async def _get_page(
    client: httpx.AsyncClient,
    offset: int,
) -> tuple[list[dict] | None, bool]:
    """Return (items, finished). items=None means truncated error."""
    for attempt in range(_MAX_RETRIES):
        try:
            response = await client.get(
                "/markets",
                params={"active": "true", "limit": _PAGE_SIZE, "offset": offset},
            )
            response.raise_for_status()
            return _raw_items(response.json()), False
        except httpx.TimeoutException:
            logger.error("[polymarket] timeout")
            return None, False
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 422:
                return [], True
            if exc.response.status_code == 429 and attempt < _MAX_RETRIES - 1:
                await asyncio.sleep(2**attempt)
                continue
            if exc.response.status_code == 429:
                logger.error("[polymarket] HTTP 429: rate limited")
            else:
                logger.error("[polymarket] HTTP %s", exc.response.status_code)
            return None, False
        except Exception as exc:
            logger.error("[polymarket] Unexpected error: %s", exc)
            return None, False
    return None, False


def _parse_outcome_prices(raw: object) -> tuple[Decimal, Decimal] | None:
    try:
        if raw is None:
            prices: list[object] = ["0.5", "0.5"]
        elif isinstance(raw, str):
            prices = json.loads(raw)
        else:
            prices = raw  # type: ignore[assignment]
        yes_price = Decimal(str(prices[0]))
        no_price = Decimal(str(prices[1]))
        return yes_price, no_price
    except (json.JSONDecodeError, IndexError, InvalidOperation, TypeError, ValueError):
        return None


def _normalize_market(raw: dict) -> NormalizedMarket | None:
    try:
        if raw.get("closed"):
            return None

        prices = _parse_outcome_prices(raw.get("outcomePrices"))
        if prices is None:
            return None

        yes_price, no_price = prices
        question = raw["question"]
        closes_at = parse_market_timestamp(raw.get("endDate")) or parse_market_timestamp(
            raw.get("endDateIso")
        )
        return NormalizedMarket(
            exchange="polymarket",
            external_id=str(raw["id"]),
            slug=raw.get("slug", ""),
            question=question,
            category=detect_category(question),
            yes_price=yes_price,
            no_price=no_price,
            volume_24h=Decimal(str(raw.get("volume", "0"))),
            liquidity=Decimal(str(raw.get("liquidity", "0"))),
            is_active=bool(raw.get("active", True)),
            closes_at=closes_at,
        )
    except (KeyError, InvalidOperation, TypeError, ValueError):
        return None


def _normalize_items(items: list[dict]) -> list[NormalizedMarket]:
    markets: list[NormalizedMarket] = []
    for item in items:
        normalized = _normalize_market(item)
        if normalized is not None:
            markets.append(normalized)
    return markets


async def fetch_polymarket_markets() -> FetchResult:
    markets: list[NormalizedMarket] = []
    offset = 0
    truncated = False

    async with httpx.AsyncClient(
        base_url=settings.POLYMARKET_API_BASE,
        timeout=httpx.Timeout(10.0, connect=5.0),
        headers={"Accept": "application/json"},
    ) as client:
        while True:
            raw_items, finished = await _get_page(client, offset)
            if raw_items is None:
                truncated = True
                break
            if not raw_items:
                break

            markets.extend(_normalize_items(raw_items))
            if finished or len(raw_items) < _PAGE_SIZE:
                break
            offset += _PAGE_SIZE
            await asyncio.sleep(0.1)

    return FetchResult(markets=markets, truncated=truncated)
