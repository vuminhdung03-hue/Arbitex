#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

if grep -q '^OPENAI_API_KEY=sk-your-openai-key-here' .env 2>/dev/null; then
  echo "Feature 11 verify requires a real OPENAI_API_KEY in .env"
  exit 1
fi

echo "==> Building and starting services..."
docker compose up --build -d
docker compose stop beat >/dev/null

echo "==> Waiting for worker to register tasks..."
for _ in $(seq 1 60); do
  if docker compose logs worker 2>&1 | tail -30 | grep -q "backend.worker.tasks.ingest_all"; then
    break
  fi
  sleep 1
done

echo "==> Purging queued Celery tasks from beat startup race"
docker compose exec -T worker celery -A backend.worker.celery_app purge -f >/dev/null
docker compose restart worker >/dev/null
for _ in $(seq 1 60); do
  if docker compose logs worker 2>&1 | tail -30 | grep -q "backend.worker.tasks.ingest_all"; then
    break
  fi
  sleep 1
done

echo "==> [1/4] analyze_signal with no news returns valid taxonomy"
docker compose exec -T worker python -c "
import asyncio
from decimal import Decimal

from backend.models.base import utcnow
from backend.models.market import Market
from backend.models.signal import Signal
from backend.rag.analyzer import VALID_CAUSES, VALID_DURABILITY, analyze_signal

async def main():
    market_a = Market(
        exchange='polymarket',
        external_id='verify-analyzer-poly',
        slug='verify-analyzer-poly',
        question='Will the Federal Reserve cut interest rates in June 2026?',
        category='economics',
        is_active=True,
    )
    market_b = Market(
        exchange='kalshi',
        external_id='verify-analyzer-kalshi',
        slug='verify_analyzer_kalshi',
        question='Will the Federal Reserve cut interest rates in June 2026?',
        category='economics',
        is_active=True,
    )
    signal = Signal(
        type='arb',
        market_a_id=market_a.id,
        market_b_id=market_b.id,
        yes_price_a=Decimal('0.6000'),
        yes_price_b=Decimal('0.4500'),
        gap_pct=Decimal('15.0000'),
    )
    result = await analyze_signal(signal, market_a, market_b, news=[], past_signals=[])
    assert result['cause'] in VALID_CAUSES
    assert result['durability'] in VALID_DURABILITY
    assert len(result['news_context']) == 0, 'must not fabricate news when none provided'
    print('no_news_ok')

asyncio.run(main())
" 2>&1 | tee /tmp/verify-f11-no-news.log

grep -q "no_news_ok" /tmp/verify-f11-no-news.log

echo "==> [2/4] analyze_signal with seeded news populates news_context"
docker compose exec -T worker python -c "
import asyncio
from decimal import Decimal

from backend.models.base import utcnow
from backend.models.market import Market
from backend.models.news_article import NewsArticle
from backend.models.signal import Signal
from backend.rag.analyzer import analyze_signal

async def main():
    now = utcnow()
    market_a = Market(
        exchange='polymarket',
        external_id='verify-analyzer-poly-2',
        slug='verify-analyzer-poly-2',
        question='Will the Federal Reserve cut interest rates in June 2026?',
        category='economics',
        is_active=True,
    )
    market_b = Market(
        exchange='kalshi',
        external_id='verify-analyzer-kalshi-2',
        slug='verify_analyzer_kalshi_2',
        question='Will the Federal Reserve cut interest rates in June 2026?',
        category='economics',
        is_active=True,
    )
    signal = Signal(
        type='arb',
        market_a_id=market_a.id,
        market_b_id=market_b.id,
        yes_price_a=Decimal('0.6000'),
        yes_price_b=Decimal('0.4500'),
        gap_pct=Decimal('15.0000'),
    )
    news = [
        NewsArticle(
            url='https://verify.example/fed-cut',
            title='Fed signals potential rate cut',
            summary='Federal Reserve officials hint at a June rate cut amid cooling inflation.',
            source='verify',
            category='economics',
            published_at=now,
        ),
    ]
    result = await analyze_signal(signal, market_a, market_b, news=news, past_signals=[])
    assert isinstance(result['news_context'], list)
    assert len(result['news_context']) >= 1
    print('with_news_ok')

asyncio.run(main())
" 2>&1 | tee /tmp/verify-f11-with-news.log

grep -q "with_news_ok" /tmp/verify-f11-with-news.log

echo "==> [3/4] analyze_signal references historical precedent when provided"
docker compose exec -T worker python -c "
import asyncio
from decimal import Decimal
from uuid import uuid4

from backend.models.market import Market
from backend.models.signal import Signal
from backend.rag.analyzer import analyze_signal

async def main():
    market_a = Market(
        exchange='polymarket',
        external_id='verify-analyzer-poly-3',
        slug='verify-analyzer-poly-3',
        question='Will Bitcoin reach 150k in 2026?',
        category='crypto',
        is_active=True,
    )
    market_b = Market(
        exchange='kalshi',
        external_id='verify-analyzer-kalshi-3',
        slug='verify_analyzer_kalshi_3',
        question='Will Bitcoin reach 150k in 2026?',
        category='crypto',
        is_active=True,
    )
    signal = Signal(
        type='arb',
        market_a_id=market_a.id,
        market_b_id=market_b.id,
        yes_price_a=Decimal('0.5500'),
        yes_price_b=Decimal('0.4000'),
        gap_pct=Decimal('15.0000'),
    )
    past_signal = Signal(
        id=uuid4(),
        type='arb',
        market_a_id=market_a.id,
        market_b_id=market_b.id,
        yes_price_a=Decimal('0.5200'),
        yes_price_b=Decimal('0.3800'),
        gap_pct=Decimal('14.0000'),
        analysis_status='complete',
        outcome_status='persisted',
    )
    result = await analyze_signal(
        signal,
        market_a,
        market_b,
        news=[],
        past_signals=[(past_signal, None)],
    )
    precedent = result['historical_precedent'].lower()
    assert precedent, 'expected historical_precedent text'
    assert 'persist' in precedent or 'histor' in precedent or 'prior' in precedent or '14' in precedent
    print('with_past_ok')

asyncio.run(main())
" 2>&1 | tee /tmp/verify-f11-with-past.log

grep -q "with_past_ok" /tmp/verify-f11-with-past.log

echo "==> [4/4] analyzer module self-check"
docker compose exec -T worker python -m backend.rag.analyzer

echo "==> Restarting beat"
docker compose start beat >/dev/null

echo ""
echo "All Feature 11 verify steps passed."
