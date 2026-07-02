import logging

from openai import AsyncOpenAI

from backend.config import settings
from backend.learning.pattern_extractor import PatternRecord
from backend.rag.analyzer import _sanitize_prompt_text
from backend.rag.openai_retry import call_with_retry

logger = logging.getLogger(__name__)

openai_client = AsyncOpenAI(api_key=settings.OPENAI_API_KEY)


def pattern_lines_for_prompt(patterns: list[PatternRecord]) -> str:
    lines: list[str] = []
    for p in patterns[:20]:
        cat = _sanitize_prompt_text(p.category or "all", max_len=32)
        cause = _sanitize_prompt_text(p.cause or "-", max_len=32)
        lines.append(
            f"- {p.pattern_type} | {cat} | cause={cause} | "
            f"metric={float(p.metric_value):.2f} | n={p.sample_size}"
        )
    return "\n".join(lines)


async def synthesize_prompt_rules(patterns: list[PatternRecord]) -> str | None:
    """One GPT call: turn SQL patterns into 3-5 analyst rules for the system prompt."""
    if not settings.PROMPT_SYNTHESIS_ENABLED or len(patterns) < 3:
        return None

    summary = pattern_lines_for_prompt(patterns)
    prompt = (
        "You are improving a prediction-market arb analyst's instructions.\n"
        "Given these statistical patterns from resolved signals, write 3-5 bullet rules "
        "the analyst should follow. Be specific and grounded in the data. "
        "No markdown, plain bullets starting with '- '.\n\n"
        f"PATTERNS:\n{summary}"
    )

    async def _request() -> str | None:
        response = await openai_client.chat.completions.create(
            model="gpt-4o-mini",
            temperature=0.2,
            max_tokens=300,
            messages=[{"role": "user", "content": prompt}],
        )
        text = (response.choices[0].message.content or "").strip()
        return text[:1200] if text else None

    try:
        return await call_with_retry(_request, max_retries=2, log_tag="prompt_synthesizer", logger=logger)
    except Exception as exc:
        logger.error("[prompt_synthesizer] failed: %s", exc)
        return None


if __name__ == "__main__":
    from decimal import Decimal

    lines = pattern_lines_for_prompt(
        [
            PatternRecord(
                pattern_type="cause_accuracy",
                category="economics",
                cause="liquidity_imbalance",
                sample_size=10,
                metric_value=Decimal("0.8"),
                metadata={},
            )
        ]
    )
    assert "liquidity_imbalance" in lines
    print("prompt_synthesizer self-check ok")
