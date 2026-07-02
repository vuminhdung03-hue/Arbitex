from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel

from backend.schemas.market import MarketResponse


class NewsContextItem(BaseModel):
    headline: str
    source: str
    relevance: str
    published_at: str


class SignalAnalysis(BaseModel):
    summary: str
    durability: str
    durability_reason: str
    cause: str
    cause_confidence: float
    news_context: list[NewsContextItem]
    historical_precedent: str
    confidence: int


class SignalResponse(BaseModel):
    id: UUID
    type: str
    market_a: MarketResponse
    market_b: MarketResponse | None
    gap_pct: Decimal
    implied_profit_pct: Decimal | None
    overpriced_side: str | None
    match_quality: str | None = None
    equivalence_reason: str | None = None
    analysis: SignalAnalysis | None
    analysis_status: str
    outcome_status: str | None
    detected_at: datetime


class SignalListResponse(BaseModel):
    signals: list[SignalResponse]
    total: int
