import asyncio
import logging
from typing import Awaitable, Callable, TypeVar

from openai import (
    APIConnectionError,
    APITimeoutError,
    InternalServerError,
    RateLimitError,
)

TRANSIENT_OPENAI_ERRORS = (
    APIConnectionError,
    APITimeoutError,
    InternalServerError,
    RateLimitError,
)

T = TypeVar("T")


async def call_with_retry(
    fn: Callable[[], Awaitable[T]],
    *,
    max_retries: int,
    log_tag: str,
    logger: logging.Logger,
    initial_delay: float = 2.0,
) -> T:
    """Retry an OpenAI call on transient errors with exponential backoff.
    Raises the last transient error once retries are exhausted."""
    delay = initial_delay
    last_exc: Exception | None = None
    for attempt in range(max_retries + 1):
        try:
            return await fn()
        except TRANSIENT_OPENAI_ERRORS as exc:
            last_exc = exc
            if attempt >= max_retries:
                break
            logger.warning("[%s] transient OpenAI error, retry in %.0fs: %s", log_tag, delay, exc)
            await asyncio.sleep(delay)
            delay *= 2
    raise last_exc  # type: ignore[misc]


if __name__ == "__main__":
    class _FakeTransientError(Exception):
        pass

    async def _demo() -> None:
        calls = {"n": 0}

        async def flaky() -> str:
            calls["n"] += 1
            if calls["n"] < 2:
                raise _FakeTransientError("simulated transient failure")
            return "ok"

        import backend.rag.openai_retry as mod

        original = mod.TRANSIENT_OPENAI_ERRORS
        mod.TRANSIENT_OPENAI_ERRORS = (_FakeTransientError,)
        try:
            result = await call_with_retry(
                flaky, max_retries=2, log_tag="demo", logger=logging.getLogger("demo"), initial_delay=0.01
            )
            assert result == "ok" and calls["n"] == 2

            async def always_fails() -> str:
                raise _FakeTransientError("always fails")

            try:
                await call_with_retry(
                    always_fails, max_retries=1, log_tag="demo", logger=logging.getLogger("demo"), initial_delay=0.01
                )
            except _FakeTransientError:
                pass
            else:
                raise SystemExit("expected _FakeTransientError to propagate after retries exhausted")
        finally:
            mod.TRANSIENT_OPENAI_ERRORS = original

    asyncio.run(_demo())
    print("openai_retry self-check ok")
