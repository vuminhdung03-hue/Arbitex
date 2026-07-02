from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, Numeric, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from backend.models.base import Base, utcnow


class Signal(Base):
    __tablename__ = "signals"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    type: Mapped[str] = mapped_column(String(32))
    market_a_id: Mapped[UUID] = mapped_column(ForeignKey("markets.id"))
    market_b_id: Mapped[UUID | None] = mapped_column(ForeignKey("markets.id"), nullable=True)
    yes_price_a: Mapped[Decimal] = mapped_column(Numeric(6, 4))
    yes_price_b: Mapped[Decimal | None] = mapped_column(Numeric(6, 4), nullable=True)
    gap_pct: Mapped[Decimal] = mapped_column(Numeric(6, 4))
    implied_profit_pct: Mapped[Decimal | None] = mapped_column(Numeric(6, 4), nullable=True)
    overpriced_side: Mapped[str | None] = mapped_column(String(8), nullable=True)
    analysis: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    analysis_status: Mapped[str] = mapped_column(String(32), default="pending")
    outcome_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    market_resolved_outcome: Mapped[str | None] = mapped_column(String(8), nullable=True)
    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
