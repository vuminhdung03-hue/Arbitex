import hashlib
import json
import logging

import redis.asyncio as aioredis
from openai import AsyncOpenAI

from backend.config import settings
from backend.rag.openai_retry import call_with_retry

logger = logging.getLogger(__name__)

openai_client = AsyncOpenAI(api_key=settings.OPENAI_API_KEY)
redis_client = aioredis.from_url(settings.REDIS_URL, decode_responses=True)

_BATCH_SIZE = 100
_MAX_RETRIES = 3


def _cache_key(text: str) -> str:
    return f"emb:{hashlib.sha256(text.encode()).hexdigest()}"


async def _create_embeddings(batch: list[str]) -> list[list[float]]:
    async def _request() -> list[list[float]]:
        response = await openai_client.embeddings.create(
            model="text-embedding-3-small",
            input=batch,
        )
        return [item.embedding for item in response.data]

    try:
        return await call_with_retry(_request, max_retries=_MAX_RETRIES, log_tag="embedder", logger=logger)
    except Exception as exc:
        raise RuntimeError("OpenAI embedding request failed") from exc


async def embed_texts(texts: list[str]) -> list[list[float]]:
    """Return embeddings in the same order as input. Redis cache first, OpenAI for misses."""
    if not texts:
        return []

    results: list[list[float] | None] = [None] * len(texts)
    uncached_indices: list[int] = []
    uncached_texts: list[str] = []

    pipe = redis_client.pipeline()
    for text in texts:
        pipe.get(_cache_key(text))
    cached_values = await pipe.execute()

    for i, cached in enumerate(cached_values):
        if cached:
            results[i] = json.loads(cached)
        else:
            uncached_indices.append(i)
            uncached_texts.append(texts[i])

    hits = len(texts) - len(uncached_texts)
    logger.info("[embedder] cache: %d hits, %d misses", hits, len(uncached_texts))

    for batch_start in range(0, len(uncached_texts), _BATCH_SIZE):
        batch = uncached_texts[batch_start : batch_start + _BATCH_SIZE]
        batch_indices = uncached_indices[batch_start : batch_start + _BATCH_SIZE]
        embeddings = await _create_embeddings(batch)

        write_pipe = redis_client.pipeline()
        for idx, text, embedding in zip(batch_indices, batch, embeddings):
            results[idx] = embedding
            write_pipe.setex(
                _cache_key(text),
                settings.EMBEDDING_CACHE_TTL,
                json.dumps(embedding),
            )
        await write_pipe.execute()

    return results  # type: ignore[return-value]
