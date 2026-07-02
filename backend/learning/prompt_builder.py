from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.models.learned_pattern import LearnedPattern
from backend.rag.analyzer import BASE_SYSTEM_PROMPT, _sanitize_prompt_text

_LEARNED_SECTION_MAX_CHARS = 1200


async def _load_category_patterns(
    category: str,
    session: AsyncSession,
) -> list[LearnedPattern]:
    result = await session.execute(
        select(LearnedPattern)
        .where(LearnedPattern.category == category)
        .order_by(LearnedPattern.sample_size.desc())
    )
    return list(result.scalars().all())


async def _load_prompt_rules(session: AsyncSession) -> str | None:
    result = await session.execute(
        select(LearnedPattern)
        .where(LearnedPattern.pattern_type == "prompt_rules")
        .order_by(LearnedPattern.computed_at.desc())
        .limit(1)
    )
    row = result.scalar_one_or_none()
    if row is None:
        return None
    text = row.metadata_.get("text")
    return str(text)[:1200] if text else None


async def build_system_prompt(category: str | None, session: AsyncSession) -> str:
    prompt = BASE_SYSTEM_PROMPT

    rules = await _load_prompt_rules(session)
    if rules:
        prompt += f"\n\nEVOLVED ANALYST RULES (from resolved signal history):\n{rules}"

    if not category:
        return prompt

    safe_category = _sanitize_prompt_text(category, max_len=64)
    patterns = await _load_category_patterns(category, session)
    if not patterns:
        return prompt

    context_lines: list[str] = []
    for pattern in patterns:
        if pattern.pattern_type == "category_durability" and pattern.sample_size >= 10:
            context_lines.append(
                f"- In {safe_category} markets, arb signals are durable "
                f"{float(pattern.metric_value):.0%} of the time (n={pattern.sample_size})"
            )
        elif (
            pattern.pattern_type == "cause_accuracy"
            and pattern.cause
            and pattern.sample_size >= 5
        ):
            safe_cause = _sanitize_prompt_text(pattern.cause, max_len=64)
            context_lines.append(
                f"- '{safe_cause}' cause classification has been correct "
                f"{float(pattern.metric_value):.0%} of the time (n={pattern.sample_size})"
            )

    if not context_lines:
        return prompt

    learned_section = (
        f"\nLEARNED PATTERNS FOR {safe_category.upper()} MARKETS "
        f"(from historical data — use to calibrate your analysis):\n"
        + "\n".join(context_lines)
    )
    if len(learned_section) > _LEARNED_SECTION_MAX_CHARS:
        learned_section = learned_section[:_LEARNED_SECTION_MAX_CHARS] + "..."

    return prompt + learned_section


if __name__ == "__main__":
    import asyncio
    from decimal import Decimal

    from backend.database import async_session
    from backend.models.learned_pattern import LearnedPattern

    async def _self_check() -> None:
        async with async_session() as session:
            base = await build_system_prompt(None, session)
            assert base == BASE_SYSTEM_PROMPT

            no_patterns = await build_system_prompt("economics", session)
            assert no_patterns == BASE_SYSTEM_PROMPT

            session.add(
                LearnedPattern(
                    pattern_type="category_durability",
                    category="economics",
                    cause=None,
                    sample_size=12,
                    metric_value=Decimal("0.7500"),
                )
            )
            session.add(
                LearnedPattern(
                    pattern_type="cause_accuracy",
                    category="economics",
                    cause="information_lag",
                    sample_size=6,
                    metric_value=Decimal("0.8333"),
                )
            )
            await session.commit()

            enriched = await build_system_prompt("economics", session)
            assert "LEARNED PATTERNS FOR ECONOMICS MARKETS" in enriched
            assert "75%" in enriched
            assert "information_lag" in enriched

        print("prompt_builder self-check ok")

    asyncio.run(_self_check())
