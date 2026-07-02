from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal

from dateutil import parser as date_parser

CATEGORY_KEYWORDS: dict[str, list[str]] = {
    "politics": [
        "election",
        "president",
        "senate",
        "congress",
        "vote",
        "democrat",
        "republican",
        "governor",
    ],
    "economics": [
        "fed",
        "rate",
        "gdp",
        "inflation",
        "unemployment",
        "cpi",
        "fomc",
        "treasury",
    ],
    "crypto": [
        "bitcoin",
        "ethereum",
        "btc",
        "eth",
        "crypto",
        "blockchain",
        "solana",
    ],
    "sports": [
        "nba",
        "nfl",
        "mlb",
        "nhl",
        "super bowl",
        "championship",
        "playoff",
        "world series",
    ],
}


@dataclass
class FetchResult:
    markets: list["NormalizedMarket"]
    truncated: bool


@dataclass
class NormalizedMarket:
    exchange: str
    external_id: str
    slug: str
    question: str
    category: str
    yes_price: Decimal
    no_price: Decimal
    volume_24h: Decimal
    liquidity: Decimal
    is_active: bool
    closes_at: datetime | None = None


def parse_market_timestamp(raw: object) -> datetime | None:
    if raw is None:
        return None
    try:
        if isinstance(raw, (int, float)):
            return datetime.fromtimestamp(raw, tz=timezone.utc)
        parsed = date_parser.isoparse(str(raw))
        if parsed.tzinfo is None:
            return parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    except (TypeError, ValueError, OverflowError):
        return None


def detect_category(question: str) -> str:
    lower = question.lower()
    for category, keywords in CATEGORY_KEYWORDS.items():
        if any(keyword in lower for keyword in keywords):
            return category
    return "other"


if __name__ == "__main__":
    assert parse_market_timestamp("2026-07-01T12:00:00Z") is not None
    assert parse_market_timestamp(None) is None
    print("normalizer self-check ok")
