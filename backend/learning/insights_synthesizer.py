import logging

from openai import AsyncOpenAI

from backend.config import settings
from backend.learning.pattern_extractor import PatternRecord
from backend.learning.prompt_synthesizer import pattern_lines_for_prompt
from backend.rag.openai_retry import call_with_retry

logger = logging.getLogger(__name__)

openai_client = AsyncOpenAI(api_key=settings.OPENAI_API_KEY)


async def synthesize_insights_briefing(patterns: list[PatternRecord]) -> str | None:
    """One GPT call: plain-English weekly briefing for the Insights dashboard."""
    if not settings.INSIGHTS_BRIEFING_ENABLED or len(patterns) < 3:
        return None

    summary = pattern_lines_for_prompt(patterns)
    prompt = (
        "You write a concise weekly briefing for prediction-market arbitrage operators.\n"
        "Given statistical patterns from resolved signals, write 3-5 short paragraphs covering:\n"
        "- which market categories produce durable arbs\n"
        "- which classified causes are well or poorly calibrated\n"
        "- any timing or confidence patterns worth acting on\n"
        "- one practical takeaway for what to trust or ignore next week\n"
        "Use plain language, no markdown headers, no hype. Ground every claim in the data.\n\n"
        f"PATTERNS:\n{summary}"
    )

    async def _request() -> str | None:
        response = await openai_client.chat.completions.create(
            model="gpt-4o-mini",
            temperature=0.3,
            max_tokens=500,
            messages=[{"role": "user", "content": prompt}],
        )
        text = (response.choices[0].message.content or "").strip()
        return text[:2000] if text else None

    try:
        return await call_with_retry(_request, max_retries=2, log_tag="insights_synthesizer", logger=logger)
    except Exception as exc:
        logger.error("[insights_synthesizer] failed: %s", exc)
        return None


if __name__ == "__main__":
    from decimal import Decimal

    lines = pattern_lines_for_prompt(
        [
            PatternRecord(
                pattern_type="category_durability",
                category="economics",
                cause=None,
                sample_size=20,
                metric_value=Decimal("0.75"),
                metadata={},
            )
        ]
    )
    assert "economics" in lines
    print("insights_synthesizer self-check ok")
