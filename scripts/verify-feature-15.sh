#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

echo "==> Building and starting services..."
docker compose up --build -d
docker compose stop beat >/dev/null

echo "==> Waiting for worker to register tasks..."
WORKER_READY=0
for _ in $(seq 1 90); do
  if docker compose logs worker 2>&1 | grep -q "backend.worker.tasks.extract_patterns"; then
    WORKER_READY=1
    break
  fi
  sleep 1
done

if [ "$WORKER_READY" != "1" ]; then
  echo "Expected extract_patterns registered in worker output"
  docker compose logs worker 2>&1 | tail -40
  exit 1
fi

echo "==> Purging queued Celery tasks from beat startup race"
docker compose exec -T worker celery -A backend.worker.celery_app purge -f >/dev/null
docker compose restart worker >/dev/null
WORKER_READY=0
for _ in $(seq 1 90); do
  if docker compose logs worker 2>&1 | grep -q "backend.worker.tasks.extract_patterns"; then
    WORKER_READY=1
    break
  fi
  sleep 1
done
if [ "$WORKER_READY" != "1" ]; then
  echo "Expected extract_patterns registered after worker restart"
  docker compose logs worker 2>&1 | tail -40
  exit 1
fi

echo "==> Clearing verify data"
docker compose stop worker >/dev/null 2>&1 || true
docker compose exec -T postgres psql -U predge -c \
  "TRUNCATE learned_patterns, signal_outcomes, signals, market_latest_prices, price_snapshots, markets, ingestion_runs RESTART IDENTITY CASCADE;"

echo "==> Starting worker for seed + pattern extract"
docker compose start worker >/dev/null
sleep 5

echo "==> [1/6] Seed 55 eligible resolved signals"
docker compose exec -T worker python -c "
import asyncio
from datetime import timedelta
from decimal import Decimal

from backend.database import async_session
from backend.models.base import utcnow
from backend.models.market import Market
from backend.models.signal import Signal
from backend.models.signal_outcome import SignalOutcome

MARKET_ID = 'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa'

async def main():
    now = utcnow()
    async with async_session() as session:
        session.add(
            Market(
                id=MARKET_ID,
                exchange='polymarket',
                external_id='verify-f15-econ',
                slug='verify-f15-econ',
                question='Will the Fed cut rates in 2026?',
                category='economics',
                is_active=False,
                resolved_outcome='yes',
                resolved_at=now,
            )
        )
        for i in range(55):
            durable = i < 30
            outcome = 'persisted' if i % 2 == 0 else 'widened'
            if not durable:
                outcome = 'closed' if i % 2 == 0 else 'narrowed'

            cause = 'information_lag' if i < 12 else 'stale_price'
            if i < 8:
                durability = 'durable' if durable else 'noise'
            elif i < 12:
                durability = 'noise' if durable else 'durable'
            else:
                durability = 'durable' if durable else 'noise'

            confidence = (i % 10) + 1
            detected_at = now - timedelta(days=2, hours=i % 24)
            gap_pct = Decimal('10.0000')
            gap_at_24h = Decimal(str(round(10.0 * (0.5 + (i % 5) * 0.1), 4)))

            signal = Signal(
                type='arb',
                market_a_id=MARKET_ID,
                market_b_id=MARKET_ID,
                yes_price_a=Decimal('0.6000'),
                yes_price_b=Decimal('0.4500'),
                gap_pct=gap_pct,
                implied_profit_pct=Decimal('13.0000'),
                analysis={
                    'summary': f'verify signal {i}',
                    'durability': durability,
                    'durability_reason': 'verify',
                    'cause': cause,
                    'cause_confidence': 0.8,
                    'news_context': [],
                    'historical_precedent': 'verify',
                    'confidence': confidence,
                },
                analysis_status='complete',
                outcome_status=outcome,
                market_resolved_outcome='yes',
                detected_at=detected_at,
            )
            session.add(signal)
            await session.flush()
            session.add(
                SignalOutcome(
                    signal_id=signal.id,
                    gap_at_1h=gap_at_24h,
                    gap_at_4h=gap_at_24h,
                    gap_at_24h=gap_at_24h,
                    checked_at_1h=now,
                    checked_at_4h=now,
                    checked_at_24h=now,
                )
            )
        await session.commit()
    print('seeded_signals=55')

asyncio.run(main())
" 2>&1 | tee /tmp/verify-f15-seed.log
grep -q "seeded_signals=55" /tmp/verify-f15-seed.log

echo "==> [2/6] Run extract_patterns"
docker compose exec -T postgres psql -U predge -c \
  "UPDATE ingestion_runs SET status='failed', error='verify cleanup', completed_at=now()
   WHERE run_type='patterns' AND status='running';"
docker compose exec -T worker python -c "
import logging
logging.basicConfig(level=logging.INFO, format='%(message)s')
from backend.worker.async_runner import run_async_task
from backend.worker.tasks import _extract_patterns_async

run_async_task(_extract_patterns_async())
print('extract_patterns_done')
" 2>&1 | tee /tmp/verify-f15-extract.log
grep -q "extract_patterns_done" /tmp/verify-f15-extract.log
grep -q "\[tasks/extract_patterns\] computed" /tmp/verify-f15-extract.log

echo "==> [3/6] learned_patterns populated with valid metrics"
PATTERN_COUNT=$(docker compose exec -T postgres psql -U predge -t -A -c \
  "SELECT count(*) FROM learned_patterns;")
PATTERN_COUNT=$(echo "$PATTERN_COUNT" | tr -d '[:space:]')
if [ "$PATTERN_COUNT" -lt 3 ]; then
  echo "Expected at least 3 learned_patterns rows, found $PATTERN_COUNT"
  exit 1
fi

INVALID=$(docker compose exec -T postgres psql -U predge -t -A -c \
  "SELECT count(*) FROM learned_patterns WHERE metric_value < 0 OR metric_value > 1;")
INVALID=$(echo "$INVALID" | tr -d '[:space:]')
if [ "$INVALID" != "0" ]; then
  echo "Expected all metric_value in [0,1], found $INVALID invalid rows"
  exit 1
fi

CAT_RATE=$(docker compose exec -T postgres psql -U predge -t -A -c \
  "SELECT metric_value FROM learned_patterns WHERE pattern_type = 'category_durability' AND category = 'economics';")
CAT_RATE=$(echo "$CAT_RATE" | tr -d '[:space:]')
if [ "$CAT_RATE" != "0.5455" ]; then
  echo "Expected economics category_durability 0.5455 (30/55), found '$CAT_RATE'"
  exit 1
fi

CAT_N=$(docker compose exec -T postgres psql -U predge -t -A -c \
  "SELECT sample_size FROM learned_patterns WHERE pattern_type = 'category_durability' AND category = 'economics';")
CAT_N=$(echo "$CAT_N" | tr -d '[:space:]')
if [ "$CAT_N" != "55" ]; then
  echo "Expected category sample_size 55, found '$CAT_N'"
  exit 1
fi

CAUSE_RATE=$(docker compose exec -T postgres psql -U predge -t -A -c \
  "SELECT metric_value FROM learned_patterns WHERE pattern_type = 'cause_accuracy' AND cause = 'information_lag';")
CAUSE_RATE=$(echo "$CAUSE_RATE" | tr -d '[:space:]')
if [ "$CAUSE_RATE" != "0.6667" ]; then
  echo "Expected information_lag cause_accuracy 0.6667 (8/12), found '$CAUSE_RATE'"
  exit 1
fi

echo "==> [4/6] Re-run updates rows without duplicates"
BEFORE=$(docker compose exec -T postgres psql -U predge -t -A -c \
  "SELECT count(*) FROM learned_patterns;")
BEFORE=$(echo "$BEFORE" | tr -d '[:space:]')
docker compose exec -T worker python -c "
import logging
logging.basicConfig(level=logging.INFO, format='%(message)s')
from backend.worker.async_runner import run_async_task
from backend.worker.tasks import _extract_patterns_async

run_async_task(_extract_patterns_async())
" >/dev/null
AFTER=$(docker compose exec -T postgres psql -U predge -t -A -c \
  "SELECT count(*) FROM learned_patterns;")
AFTER=$(echo "$AFTER" | tr -d '[:space:]')
if [ "$BEFORE" != "$AFTER" ]; then
  echo "Expected same pattern row count after re-run, before=$BEFORE after=$AFTER"
  exit 1
fi

echo "==> [5/6] build_system_prompt includes learned patterns"
docker compose exec -T worker python -c "
import asyncio
from backend.database import async_session
from backend.learning.prompt_builder import build_system_prompt

async def main():
    async with async_session() as session:
        prompt = await build_system_prompt('economics', session)
    assert 'LEARNED PATTERNS FOR ECONOMICS MARKETS' in prompt
    assert 'information_lag' in prompt
    print('prompt_enriched_ok')

asyncio.run(main())
" 2>&1 | tee /tmp/verify-f15-prompt.log
grep -q "prompt_enriched_ok" /tmp/verify-f15-prompt.log

echo "==> [6/6] Below-minimum eligible signals completes without failure"
docker compose exec -T postgres psql -U predge -c \
  "TRUNCATE learned_patterns, signal_outcomes, signals RESTART IDENTITY CASCADE;"
docker compose exec -T worker python -c "
import logging
logging.basicConfig(level=logging.INFO, format='%(message)s')
from backend.worker.async_runner import run_async_task
from backend.worker.tasks import _extract_patterns_async

run_async_task(_extract_patterns_async())
print('low_signal_done')
" 2>&1 | tee /tmp/verify-f15-low.log
grep -q "low_signal_done" /tmp/verify-f15-low.log
grep -q "only 0 eligible signals" /tmp/verify-f15-low.log
RUN_STATUS=$(docker compose exec -T postgres psql -U predge -t -A -c \
  "SELECT status FROM ingestion_runs WHERE run_type = 'patterns' ORDER BY started_at DESC LIMIT 1;")
RUN_STATUS=$(echo "$RUN_STATUS" | tr -d '[:space:]')
if [ "$RUN_STATUS" != "completed" ]; then
  echo "Expected patterns ingestion_run completed on low signal count, found '$RUN_STATUS'"
  exit 1
fi

echo "==> module self-checks"
docker compose exec -T worker python -m backend.learning.pattern_extractor
docker compose exec -T worker python -m backend.learning.calibrator

echo "==> Restarting beat"
docker compose start beat >/dev/null

echo ""
echo "All Feature 15 verify steps passed."
