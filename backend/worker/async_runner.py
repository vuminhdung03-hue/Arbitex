import asyncio
from collections.abc import Coroutine
from typing import TypeVar

from backend.database import engine

T = TypeVar("T")

_worker_loop: asyncio.AbstractEventLoop | None = None


def run_async_task(coro: Coroutine[object, object, T]) -> T:
    """Run async code inside Celery's sync worker process.

    ponytail: one loop per fork — asyncio.run() closes the loop after each task,
    but SQLAlchemy/OpenAI/Redis clients are module singletons bound to the first loop.
    """
    global _worker_loop

    async def _run() -> T:
        try:
            return await coro
        finally:
            await engine.dispose()

    if _worker_loop is None or _worker_loop.is_closed():
        _worker_loop = asyncio.new_event_loop()
        asyncio.set_event_loop(_worker_loop)
    return _worker_loop.run_until_complete(_run())
