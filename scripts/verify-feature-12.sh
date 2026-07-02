#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

if grep -q '^OPENAI_API_KEY=sk-your-openai-key-here' .env 2>/dev/null; then
  echo "Feature 12 verify requires a real OPENAI_API_KEY in .env"
  exit 1
fi

echo "==> Building and starting services..."
docker compose up --build -d
docker compose stop beat >/dev/null

echo "==> Waiting for worker to register tasks..."
for _ in $(seq 1 60); do
  if docker compose logs worker 2>&1 | tail -40 | grep -q "backend.worker.tasks.analyze_signal_task"; then
    break
  fi
  sleep 1
done

if ! docker compose logs worker 2>&1 | tail -40 | grep -q "backend.worker.tasks.analyze_signal_task"; then
  echo "Expected analyze_signal_task registered in worker output"
  docker compose logs worker 2>&1 | tail -40
  exit 1
fi

echo "==> Purging queued Celery tasks from beat startup race"
docker compose exec -T worker celery -A backend.worker.celery_app purge -f >/dev/null
docker compose restart worker >/dev/null
for _ in $(seq 1 60); do
  if docker compose logs worker 2>&1 | tail -40 | grep -q "backend.worker.tasks.analyze_signal_task"; then
    break
  fi
  sleep 1
done

echo "==> Clearing verify data"
docker compose exec -T redis redis-cli --scan --pattern 'emb:*' | while read -r key; do
  docker compose exec -T redis redis-cli DEL "$key" >/dev/null
done
docker compose exec -T postgres psql -U predge -c \
  "TRUNCATE learned_patterns, signal_outcomes, signals, news_articles, market_latest_prices, price_snapshots, markets RESTART IDENTITY CASCADE;"

echo "==> [1/6] Seed pending signal and enqueue analyze_signal_task"
SIGNAL_ID=$(docker compose exec -T worker python -c "
import asyncio
from decimal import Decimal
from uuid import UUID

from backend.database import async_session
from backend.models.base import utcnow
from backend.models.market import Market
from backend.models.market_latest_price import MarketLatestPrice
from backend.models.signal import Signal
from backend.rag.embedder import embed_texts

POLY_Q = 'Will the Federal Reserve cut interest rates in June 2026?'
KALSHI_Q = 'Fed rate cut by June 2026?'

async def main():
    poly_emb, kalshi_emb = await embed_texts([POLY_Q, KALSHI_Q])
    async with async_session() as session:
        poly = Market(
            exchange='polymarket',
            external_id='verify-f12-poly',
            slug='verify-f12-poly',
            question=POLY_Q,
            category='economics',
            embedding=poly_emb,
            is_active=True,
        )
        kalshi = Market(
            exchange='kalshi',
            external_id='verify-f12-kalshi',
            slug='verify-f12-kalshi',
            question=KALSHI_Q,
            category='economics',
            embedding=kalshi_emb,
            is_active=True,
        )
        session.add_all([poly, kalshi])
        await session.flush()
        session.add_all([
            MarketLatestPrice(
                market_id=poly.id,
                yes_price=Decimal('0.55'),
                no_price=Decimal('0.45'),
                volume_24h=Decimal('10000'),
                liquidity=Decimal('5000'),
                captured_at=utcnow(),
            ),
            MarketLatestPrice(
                market_id=kalshi.id,
                yes_price=Decimal('0.40'),
                no_price=Decimal('0.60'),
                volume_24h=Decimal('8000'),
                liquidity=Decimal('4000'),
                captured_at=utcnow(),
            ),
        ])
        signal = Signal(
            type='arb',
            market_a_id=poly.id,
            market_b_id=kalshi.id,
            yes_price_a=Decimal('0.55'),
            yes_price_b=Decimal('0.40'),
            gap_pct=Decimal('15.0000'),
            implied_profit_pct=Decimal('12.0000'),
            analysis_status='pending',
        )
        session.add(signal)
        await session.commit()
        print(signal.id)

asyncio.run(main())
" | tr -d '[:space:]')

echo "    signal_id=$SIGNAL_ID"

docker compose exec -T worker celery -A backend.worker.celery_app call \
  backend.worker.tasks.analyze_signal_task --args="[\"$SIGNAL_ID\"]" >/dev/null

echo "==> [2/6] Wait for analysis to complete"
for _ in $(seq 1 60); do
  STATUS=$(docker compose exec -T postgres psql -U predge -tAc \
    "SELECT analysis_status FROM signals WHERE id='$SIGNAL_ID';" | tr -d '[:space:]')
  if [ "$STATUS" = "complete" ] || [ "$STATUS" = "failed" ]; then
    break
  fi
  sleep 2
done

if [ "$STATUS" != "complete" ]; then
  echo "Expected analysis_status=complete, got: $STATUS"
  docker compose logs worker 2>&1 | tail -40
  exit 1
fi

CAUSE=$(docker compose exec -T postgres psql -U predge -tAc \
  "SELECT analysis->>'cause' FROM signals WHERE id='$SIGNAL_ID';" | tr -d '[:space:]')
DURABILITY=$(docker compose exec -T postgres psql -U predge -tAc \
  "SELECT analysis->>'durability' FROM signals WHERE id='$SIGNAL_ID';" | tr -d '[:space:]')
SUMMARY=$(docker compose exec -T postgres psql -U predge -tAc \
  "SELECT analysis->>'summary' FROM signals WHERE id='$SIGNAL_ID';")

if [ -z "$CAUSE" ] || [ -z "$DURABILITY" ] || [ -z "$SUMMARY" ]; then
  echo "Expected populated analysis JSON"
  exit 1
fi
echo "    cause=$CAUSE durability=$DURABILITY"
echo "    summary=${SUMMARY:0:80}..."

echo "==> [3/6] build_system_prompt includes learned patterns when seeded"
docker compose exec -T worker python -c "
import asyncio
from decimal import Decimal

from backend.database import async_session
from backend.learning.prompt_builder import build_system_prompt
from backend.models.learned_pattern import LearnedPattern
from backend.rag.analyzer import BASE_SYSTEM_PROMPT

async def main():
    async with async_session() as session:
        session.add(
            LearnedPattern(
                pattern_type='category_durability',
                category='economics',
                cause=None,
                sample_size=12,
                metric_value=Decimal('0.7500'),
            )
        )
        await session.commit()
        prompt = await build_system_prompt('economics', session)
        assert 'LEARNED PATTERNS FOR ECONOMICS MARKETS' in prompt
        assert prompt != BASE_SYSTEM_PROMPT
    print('learned_prompt_ok')

asyncio.run(main())
"

echo "==> [4/6] AnalysisError marks signal failed (not stuck pending)"
docker compose exec -T worker python -c "
import asyncio
from decimal import Decimal
from unittest.mock import patch

from backend.database import async_session
from backend.models.base import utcnow
from backend.models.market import Market
from backend.models.signal import Signal
from backend.rag.analyzer import AnalysisError
from backend.rag.embedder import embed_texts
from backend.worker.tasks import _analyze_signal_async

async def main():
    emb = (await embed_texts(['Will inflation fall below 2% in 2026?']))[0]
    async with async_session() as session:
        market = Market(
            exchange='polymarket',
            external_id='verify-f12-fail',
            slug='verify-f12-fail',
            question='Will inflation fall below 2% in 2026?',
            category='economics',
            embedding=emb,
            is_active=True,
        )
        session.add(market)
        await session.flush()
        signal = Signal(
            type='overround',
            market_a_id=market.id,
            market_b_id=None,
            yes_price_a=Decimal('0.60'),
            yes_price_b=None,
            gap_pct=Decimal('5.0000'),
            analysis_status='pending',
        )
        session.add(signal)
        await session.commit()
        signal_id = signal.id

    with patch('backend.worker.tasks.analyze_signal', side_effect=AnalysisError('verify forced failure')):
        await _analyze_signal_async(signal_id)

    async with async_session() as session:
        failed = await session.get(Signal, signal_id)
        assert failed is not None
        assert failed.analysis_status == 'failed', failed.analysis_status
    print('failed_status_ok')

asyncio.run(main())
"

echo "==> [5/6] Exhausted retries mark signal failed (not stuck pending/processing)"
docker compose exec -T worker python -c "
import asyncio
from decimal import Decimal

from backend.database import async_session
from backend.models.market import Market
from backend.models.signal import Signal
from backend.rag.embedder import embed_texts
from backend.worker.tasks import _mark_signal_analysis_failed

async def main():
    emb = (await embed_texts(['Will oil hit 200 in 2026?']))[0]
    async with async_session() as session:
        market = Market(
            exchange='polymarket',
            external_id='verify-f12-retry-fail',
            slug='verify-f12-retry-fail',
            question='Will oil hit 200 in 2026?',
            category='economics',
            embedding=emb,
            is_active=True,
        )
        session.add(market)
        await session.flush()
        signal = Signal(
            type='overround',
            market_a_id=market.id,
            market_b_id=None,
            yes_price_a=Decimal('0.60'),
            yes_price_b=None,
            gap_pct=Decimal('5.0000'),
            analysis_status='processing',
        )
        session.add(signal)
        await session.commit()
        signal_id = signal.id

    await _mark_signal_analysis_failed(signal_id)

    async with async_session() as session:
        row = await session.get(Signal, signal_id)
        assert row is not None
        assert row.analysis_status == 'failed', row.analysis_status
    print('exhausted_retry_failed_ok')

asyncio.run(main())
"

echo "==> [6/6] prompt_builder module self-check"
docker compose exec -T postgres psql -U predge -c "DELETE FROM learned_patterns;" >/dev/null
docker compose exec -T worker python -m backend.learning.prompt_builder

echo "==> Restarting beat"
docker compose start beat >/dev/null

echo ""
echo "All Feature 12 verify steps passed."
