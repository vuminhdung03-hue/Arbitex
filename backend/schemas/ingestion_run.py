from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel


class IngestionRunResponse(BaseModel):
    id: UUID
    run_type: str
    status: str
    markets_fetched: int | None
    signals_found: int | None
    articles_fetched: int | None
    outcomes_tracked: int | None
    error: str | None
    started_at: datetime
    completed_at: datetime | None

    model_config = {"from_attributes": True}


class LearnedPatternResponse(BaseModel):
    id: UUID
    pattern_type: str
    category: str | None
    cause: str | None
    sample_size: int
    metric_value: Decimal
    metadata: dict
    computed_at: datetime


class PatternTypeGroup(BaseModel):
    pattern_type: str
    patterns: list[LearnedPatternResponse]


class CalibrationEntry(BaseModel):
    cause: str
    accuracy: float
    sample_size: int


class CalibrationResponse(BaseModel):
    scores: list[CalibrationEntry]


class SystemRunTypeGroup(BaseModel):
    run_type: str
    runs: list[IngestionRunResponse]


class InsightsBriefingResponse(BaseModel):
    text: str | None
    computed_at: datetime | None
