import logging
from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException

from backend.schemas.health import HealthResponse

logger = logging.getLogger(__name__)

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
async def health_check() -> HealthResponse:
    try:
        return HealthResponse(status="ok", timestamp=datetime.now(UTC))
    except Exception as e:
        logger.error("[health/check] %s", e)
        raise HTTPException(status_code=500, detail="Internal server error") from e
