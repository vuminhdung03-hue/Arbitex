import asyncio
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import httpx

from backend.config import settings
from backend.ingestion.kalshi import request_headers
from backend.ingestion.normalizer import parse_market_timestamp
from backend.ingestion.polymarket import _parse_outcome_prices
from backend.models.base import utcnow

logger = logging.getLogger(__name__)

_PAGE_SIZE = 100
_MAX_RETRIES = 4
_LOOKBACK_HOURS = 24
# ponytail: cap pagination — upgrade path: filter to DB external_ids before fetch
_MAX_PAGES = 100


@dataclass(frozen=True)
class MarketResolution:
    exchange: str
    external_id: str
    resolved_outcome: str
    resolved_at: datetime


def _winning_outcome(yes_price: Decimal, no_price: Decimal) -> str | None:
    if yes_price >= Decimal("0.99") and no_price <= Decimal("0.01"):
        return "yes"
    if no_price >= Decimal("0.99") and yes_price <= Decimal("0.01"):
        return "no"
    return None


def parse_polymarket_resolution(raw: dict) -> MarketResolution | None:
    try:
        if not raw.get("closed") and raw.get("active", True):
            return None

        prices = _parse_outcome_prices(raw.get("outcomePrices"))
        if prices is None:
            return None

        outcome = _winning_outcome(prices[0], prices[1])
        if outcome is None:
            return None

        resolved_at = (
            parse_market_timestamp(raw.get("closedTime"))
            or parse_market_timestamp(raw.get("endDate"))
            or parse_market_timestamp(raw.get("endDateIso"))
            or utcnow()
        )
        return MarketResolution(
            exchange="polymarket",
            external_id=str(raw["id"]),
            resolved_outcome=outcome,
            resolved_at=resolved_at,
        )
    except (KeyError, TypeError, ValueError):
        return None


def parse_kalshi_resolution(raw: dict) -> MarketResolution | None:
    try:
        result = str(raw.get("result", "")).lower()
        if result not in ("yes", "no"):
            return None

        ticker = raw.get("ticker")
        if not ticker:
            return None

        # ponytail: fall back to utcnow() when Kalshi omits close timestamps
        resolved_at = (
            parse_market_timestamp(raw.get("settlement_ts"))
            or parse_market_timestamp(raw.get("close_time"))
            or parse_market_timestamp(raw.get("expiration_time"))
            or parse_market_timestamp(raw.get("expected_expiration_time"))
            or utcnow()
        )
        return MarketResolution(
            exchange="kalshi",
            external_id=str(ticker),
            resolved_outcome=result,
            resolved_at=resolved_at,
        )
    except (TypeError, ValueError):
        return None


def _within_lookback(resolved_at: datetime, cutoff: datetime) -> bool:
    if resolved_at.tzinfo is None:
        resolved_at = resolved_at.replace(tzinfo=timezone.utc)
    return resolved_at >= cutoff


async def _get_polymarket_page(
    client: httpx.AsyncClient,
    *,
    offset: int,
    after_ts: int,
) -> tuple[list[dict] | None, bool]:
    for attempt in range(_MAX_RETRIES):
        try:
            response = await client.get(
                "/markets",
                params={
                    "closed": "true",
                    "after": after_ts,
                    "limit": _PAGE_SIZE,
                    "offset": offset,
                },
            )
            response.raise_for_status()
            raw = response.json()
            items = raw if isinstance(raw, list) else raw.get("markets", [])
            return items, len(items) < _PAGE_SIZE
        except httpx.TimeoutException:
            logger.error("[resolution/polymarket] timeout")
            return None, True
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 422:
                return [], True
            if exc.response.status_code == 429 and attempt < _MAX_RETRIES - 1:
                await asyncio.sleep(2**attempt)
                continue
            logger.error("[resolution/polymarket] HTTP %s", exc.response.status_code)
            return None, True
        except Exception as exc:
            logger.error("[resolution/polymarket] unexpected error: %s", exc)
            return None, True
    return None, True


async def fetch_polymarket_resolutions() -> list[MarketResolution]:
    cutoff = utcnow() - timedelta(hours=_LOOKBACK_HOURS)
    after_ts = int(cutoff.timestamp())
    resolutions: list[MarketResolution] = []
    offset = 0
    pages = 0
    truncated = False

    async with httpx.AsyncClient(
        base_url=settings.POLYMARKET_API_BASE,
        timeout=httpx.Timeout(10.0, connect=5.0),
        headers={"Accept": "application/json"},
    ) as client:
        while True:
            items, finished = await _get_polymarket_page(
                client,
                offset=offset,
                after_ts=after_ts,
            )
            if items is None:
                truncated = True
                break
            if not items:
                break

            for item in items:
                parsed = parse_polymarket_resolution(item)
                if parsed is None:
                    continue
                if _within_lookback(parsed.resolved_at, cutoff):
                    resolutions.append(parsed)

            if finished:
                break
            pages += 1
            if pages >= _MAX_PAGES:
                truncated = True
                logger.warning("[resolution/polymarket] hit page cap %s", _MAX_PAGES)
                break
            offset += _PAGE_SIZE
            await asyncio.sleep(0.1)

    if truncated:
        logger.warning("[resolution/polymarket] fetch truncated")
    logger.info("[resolution/polymarket] fetched %d resolutions", len(resolutions))
    return resolutions


async def _get_kalshi_page(
    client: httpx.AsyncClient,
    params: dict[str, str | int],
) -> dict | None:
    for attempt in range(_MAX_RETRIES):
        try:
            response = await client.get("/trade-api/v2/markets", params=params)
            response.raise_for_status()
            return response.json()
        except httpx.TimeoutException:
            logger.error("[resolution/kalshi] timeout")
            return None
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 429 and attempt < _MAX_RETRIES - 1:
                await asyncio.sleep(2**attempt)
                continue
            logger.error("[resolution/kalshi] HTTP %s", exc.response.status_code)
            return None
        except Exception as exc:
            logger.error("[resolution/kalshi] unexpected error: %s", exc)
            return None
    return None


async def fetch_kalshi_resolutions() -> list[MarketResolution]:
    cutoff = utcnow() - timedelta(hours=_LOOKBACK_HOURS)
    min_settled_ts = int(cutoff.timestamp())
    resolutions: list[MarketResolution] = []
    cursor: str | None = None
    pages = 0
    truncated = False

    async with httpx.AsyncClient(
        base_url=settings.KALSHI_API_BASE,
        timeout=httpx.Timeout(10.0, connect=5.0),
        headers=request_headers(),
    ) as client:
        while True:
            params: dict[str, str | int] = {
                "status": "settled",
                "limit": _PAGE_SIZE,
                "mve_filter": "exclude",
                "min_settled_ts": min_settled_ts,
            }
            if cursor:
                params["cursor"] = cursor

            payload = await _get_kalshi_page(client, params)
            if payload is None:
                truncated = True
                break

            raw_markets = payload.get("markets", [])
            for item in raw_markets:
                parsed = parse_kalshi_resolution(item)
                if parsed is None:
                    continue
                if _within_lookback(parsed.resolved_at, cutoff):
                    resolutions.append(parsed)

            if not raw_markets or len(raw_markets) < _PAGE_SIZE:
                break

            pages += 1
            if pages >= _MAX_PAGES:
                truncated = True
                logger.warning("[resolution/kalshi] hit page cap %s", _MAX_PAGES)
                break

            cursor = payload.get("cursor")
            if not cursor:
                break
            await asyncio.sleep(0.15)

    if truncated:
        logger.warning("[resolution/kalshi] fetch truncated")
    logger.info("[resolution/kalshi] fetched %d resolutions", len(resolutions))
    return resolutions


async def fetch_resolutions() -> list[MarketResolution]:
    resolutions: list[MarketResolution] = []
    seen: set[tuple[str, str]] = set()

    for fetcher, name in (
        (fetch_polymarket_resolutions, "polymarket"),
        (fetch_kalshi_resolutions, "kalshi"),
    ):
        try:
            fetched = await fetcher()
            for resolution in fetched:
                key = (resolution.exchange, resolution.external_id)
                if key in seen:
                    continue
                seen.add(key)
                resolutions.append(resolution)
        except Exception as exc:
            logger.error("[resolution] %s failed: %s", name, exc)

    return resolutions


if __name__ == "__main__":
    poly_yes = parse_polymarket_resolution(
        {
            "id": "123",
            "closed": True,
            "active": False,
            "outcomePrices": '["1", "0"]',
            "closedTime": "2026-07-01T12:00:00Z",
        }
    )
    assert poly_yes is not None and poly_yes.resolved_outcome == "yes"

    poly_open = parse_polymarket_resolution(
        {"id": "124", "closed": False, "active": True, "outcomePrices": '["0.6", "0.4"]'}
    )
    assert poly_open is None

    kalshi_no = parse_kalshi_resolution(
        {
            "ticker": "KXTEST-YES",
            "result": "no",
            "close_time": "2026-07-01T15:00:00Z",
        }
    )
    assert kalshi_no is not None and kalshi_no.resolved_outcome == "no"

    assert _winning_outcome(Decimal("1"), Decimal("0")) == "yes"
    assert _winning_outcome(Decimal("0.5"), Decimal("0.5")) is None
    print("resolution self-check ok")
