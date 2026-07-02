import json
import logging
from dataclasses import dataclass
from uuid import UUID

import redis.asyncio as aioredis
from openai import AsyncOpenAI

from backend.config import settings
from backend.models.market import Market
from backend.rag.analyzer import _sanitize_prompt_text
from backend.rag.openai_retry import call_with_retry

logger = logging.getLogger(__name__)

openai_client = AsyncOpenAI(api_key=settings.OPENAI_API_KEY)
redis_client = aioredis.from_url(settings.REDIS_URL, decode_responses=True)

_VALID_QUALITIES = frozenset({"exact", "similar", "dubious"})
_CACHE_TTL = 7 * 86400


@dataclass(frozen=True)
class EquivalenceResult:
    match_quality: str
    reason: str
    same_proposition: bool


def _cache_key(market_a_id: UUID, market_b_id: UUID) -> str:
    lo, hi = sorted((str(market_a_id), str(market_b_id)))
    return f"equiv:{lo}:{hi}"


def drop_qualities() -> frozenset[str]:
    return frozenset(
        q.strip()
        for q in settings.EQUIVALENCE_DROP_QUALITIES.split(",")
        if q.strip()
    )


async def check_pair_equivalence(market_a: Market, market_b: Market) -> EquivalenceResult:
    """LLM check: are these two markets the same economic proposition?"""
    cached = await redis_client.get(_cache_key(market_a.id, market_b.id))
    if cached:
        data = json.loads(cached)
        return EquivalenceResult(
            match_quality=data["match_quality"],
            reason=data["reason"],
            same_proposition=data["same_proposition"],
        )

    prompt = (
        "Compare these prediction markets from two exchanges.\n"
        f"A ({market_a.exchange}): {_sanitize_prompt_text(market_a.question, max_len=200)}\n"
        f"B ({market_b.exchange}): {_sanitize_prompt_text(market_b.question, max_len=200)}\n\n"
        "Return JSON only:\n"
        '{"match_quality":"exact|similar|dubious","same_proposition":true|false,'
        '"reason":"one sentence"}\n'
        "exact = same bet and resolution; similar = related but different strike/date; "
        "dubious = different events — not arbable."
    )

    async def _request() -> EquivalenceResult:
        response = await openai_client.chat.completions.create(
            model="gpt-4o-mini",
            temperature=0.1,
            response_format={"type": "json_object"},
            max_tokens=120,
            messages=[{"role": "user", "content": prompt}],
        )
        content = response.choices[0].message.content
        if not content:
            raise ValueError("empty LLM response")
        data = json.loads(content)
        quality = data.get("match_quality", "dubious")
        if quality not in _VALID_QUALITIES:
            quality = "dubious"
        result = EquivalenceResult(
            match_quality=quality,
            reason=str(data.get("reason", ""))[:256],
            same_proposition=bool(data.get("same_proposition", False)),
        )
        await redis_client.setex(
            _cache_key(market_a.id, market_b.id),
            _CACHE_TTL,
            json.dumps(
                {
                    "match_quality": result.match_quality,
                    "reason": result.reason,
                    "same_proposition": result.same_proposition,
                }
            ),
        )
        return result

    try:
        return await call_with_retry(_request, max_retries=3, log_tag="equivalence", logger=logger)
    except (json.JSONDecodeError, ValueError, KeyError) as exc:
        logger.warning("[equivalence] parse error: %s", exc)
        return EquivalenceResult(
            match_quality="similar",
            reason="Equivalence check inconclusive — treated as similar",
            same_proposition=True,
        )
    except Exception as exc:
        logger.error("[equivalence] OpenAI failed, defaulting to similar: %s", exc)
        return EquivalenceResult(
            match_quality="similar",
            reason="Equivalence check unavailable",
            same_proposition=True,
        )


if __name__ == "__main__":
    assert drop_qualities() == frozenset({"dubious"})
    print("equivalence self-check ok")
