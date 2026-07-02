from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import DateTime, Numeric, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from backend.models.base import Base, utcnow


class LearnedPattern(Base):
    __tablename__ = "learned_patterns"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    pattern_type: Mapped[str] = mapped_column(String(64))
    category: Mapped[str | None] = mapped_column(String(64), nullable=True)
    cause: Mapped[str | None] = mapped_column(String(64), nullable=True)
    sample_size: Mapped[int] = mapped_column()
    metric_value: Mapped[Decimal] = mapped_column(Numeric(6, 4))
    metadata_: Mapped[dict] = mapped_column("metadata", JSONB, default=dict)
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    __table_args__ = (
        UniqueConstraint(
            "pattern_type",
            "category",
            "cause",
            name="uq_learned_patterns_type_category_cause",
            postgresql_nulls_not_distinct=True,
        ),
    )
