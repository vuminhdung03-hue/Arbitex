import asyncio
import logging
import subprocess
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.api import health, insights, markets, signals, websocket
from backend.api.ws_manager import ws_manager
from backend.config import settings
from backend.ws.pubsub import run_subscriber

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
_SUBSCRIBER_RETRY_SECS = 5


def configure_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    )


def run_migrations() -> None:
    logger.info("Running alembic upgrade head")
    try:
        result = subprocess.run(
            ["alembic", "upgrade", "head"],
            check=True,
            cwd=PROJECT_ROOT,
            capture_output=True,
            text=True,
        )
        if result.stdout:
            logger.info(result.stdout.strip())
    except subprocess.CalledProcessError as exc:
        stderr = (exc.stderr or "").lower()
        if "expected to match one row" not in stderr:
            raise
        # ponytail: dev reload can race two startup migrations; second retry converges.
        logger.warning("Retrying alembic upgrade after transient version-row race")
        retry_result = subprocess.run(
            ["alembic", "upgrade", "head"],
            check=True,
            cwd=PROJECT_ROOT,
            capture_output=True,
            text=True,
        )
        if retry_result.stdout:
            logger.info(retry_result.stdout.strip())


async def _handle_signal_event(payload: dict[str, Any]) -> None:
    await ws_manager.broadcast_json(payload)


async def _run_ws_subscriber() -> None:
    while True:
        try:
            await run_subscriber(_handle_signal_event)
        except asyncio.CancelledError:
            logger.info("[main/ws_subscriber] stopped")
            raise
        except Exception as exc:
            logger.error(
                "[main/ws_subscriber] %s — retrying in %ss",
                exc,
                _SUBSCRIBER_RETRY_SECS,
            )
            await asyncio.sleep(_SUBSCRIBER_RETRY_SECS)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    configure_logging()
    await asyncio.to_thread(run_migrations)
    subscriber_task = asyncio.create_task(_run_ws_subscriber())
    logger.info("Arbitex API started")
    try:
        yield
    finally:
        subscriber_task.cancel()
        try:
            await subscriber_task
        except asyncio.CancelledError:
            pass


app = FastAPI(title="Arbitex API", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS.split(","),
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health.router)
app.include_router(markets.router)
app.include_router(signals.router)
app.include_router(insights.router)
app.include_router(websocket.router)
