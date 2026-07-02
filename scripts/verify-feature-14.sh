#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

echo "==> Building and starting services..."
docker compose up --build -d
docker compose stop beat >/dev/null

echo "==> Waiting for worker to register tasks..."
WORKER_READY=0
for _ in $(seq 1 90); do
  if docker compose logs worker 2>&1 | grep -q "backend.worker.tasks.fetch_resolutions"; then
    WORKER_READY=1
    break
  fi
  sleep 1
done

if [ "$WORKER_READY" != "1" ]; then
  echo "Expected fetch_resolutions registered in worker output"
  docker compose logs worker 2>&1 | tail -40
  exit 1
fi

echo "==> Purging queued Celery tasks from beat startup race"
docker compose exec -T worker celery -A backend.worker.celery_app purge -f >/dev/null
docker compose restart worker >/dev/null
WORKER_READY=0
for _ in $(seq 1 90); do
  if docker compose logs worker 2>&1 | grep -q "backend.worker.tasks.fetch_resolutions"; then
    WORKER_READY=1
    break
  fi
  sleep 1
done
if [ "$WORKER_READY" != "1" ]; then
  echo "Expected fetch_resolutions registered after worker restart"
  docker compose logs worker 2>&1 | tail -40
  exit 1
fi

echo "==> Clearing verify data"
docker compose stop worker >/dev/null 2>&1 || true
docker compose exec -T postgres psql -U predge -c \
  "TRUNCATE signals, market_latest_prices, price_snapshots, markets, ingestion_runs RESTART IDENTITY CASCADE;"

echo "==> [1/7] Seed markets and signals"
docker compose exec -T postgres psql -U predge -c "
INSERT INTO markets (id, exchange, external_id, slug, question, category, is_active, created_at, updated_at)
VALUES
  ('11111111-1111-1111-1111-111111111101', 'polymarket', 'verify-f14-poly', 'verify-f14-poly', 'Will CPI exceed 4 percent in 2026?', 'economics', true, now(), now()),
  ('11111111-1111-1111-1111-111111111102', 'kalshi', 'VERIFY-F14-KALSHI', 'verify_f14_kalshi', 'CPI above 4 percent in 2026?', 'economics', true, now(), now()),
  ('11111111-1111-1111-1111-111111111103', 'polymarket', 'verify-f14-over-poly', 'verify-f14-over-poly', 'Will inflation exceed 5 percent?', 'economics', true, now(), now());

INSERT INTO signals (
  id, type, market_a_id, market_b_id, yes_price_a, yes_price_b, gap_pct,
  implied_profit_pct, analysis_status, detected_at
)
VALUES
  (
    '22222222-2222-2222-2222-222222222201',
    'arb',
    '11111111-1111-1111-1111-111111111101',
    '11111111-1111-1111-1111-111111111102',
    0.6000, 0.4500, 15.0000, 13.0000, 'complete',
    now() - interval '2 days'
  ),
  (
    '22222222-2222-2222-2222-222222222202',
    'overround',
    '11111111-1111-1111-1111-111111111103',
    NULL,
    0.5500, NULL, 7.0000, NULL, 'complete',
    now() - interval '1 day'
  );
"

echo "==> Starting worker for resolution apply"
docker compose start worker >/dev/null
sleep 5

echo "==> [2/7] Apply fixture resolutions (poly yes, kalshi yes)"
docker compose exec -T postgres psql -U predge -c \
  "UPDATE ingestion_runs SET status='failed', error='verify cleanup', completed_at=now()
   WHERE run_type='resolutions' AND status='running';"
docker compose exec -T worker python -c "
import logging
from datetime import datetime, timezone

logging.basicConfig(level=logging.INFO, format='%(message)s')
from backend.ingestion.resolution import MarketResolution
from backend.database import async_session
from backend.worker.async_runner import run_async_task
from backend.worker.tasks import _apply_resolutions

RESOLVED_AT = datetime(2026, 7, 1, 12, 0, tzinfo=timezone.utc)
FIXTURES = [
    MarketResolution('polymarket', 'verify-f14-poly', 'yes', RESOLVED_AT),
    MarketResolution('kalshi', 'VERIFY-F14-KALSHI', 'yes', RESOLVED_AT),
]

async def main():
    async with async_session() as session:
        applied = await _apply_resolutions(session, FIXTURES)
        await session.commit()
    print(f'resolutions_applied={applied}')

run_async_task(main())
" 2>&1 | tee /tmp/verify-f14-apply.log
grep -q "resolutions_applied=2" /tmp/verify-f14-apply.log

echo "==> [3/7] Markets marked resolved and inactive"
POLY_ROW=$(docker compose exec -T postgres psql -U predge -t -A -c \
  "SELECT resolved_outcome, is_active FROM markets WHERE external_id = 'verify-f14-poly';")
POLY_ROW=$(echo "$POLY_ROW" | tr -d '[:space:]')
if [ "$POLY_ROW" != "yes|f" ]; then
  echo "Expected poly resolved yes + inactive, found '$POLY_ROW'"
  exit 1
fi

KALSHI_ROW=$(docker compose exec -T postgres psql -U predge -t -A -c \
  "SELECT resolved_outcome, is_active FROM markets WHERE external_id = 'VERIFY-F14-KALSHI';")
KALSHI_ROW=$(echo "$KALSHI_ROW" | tr -d '[:space:]')
if [ "$KALSHI_ROW" != "yes|f" ]; then
  echo "Expected kalshi resolved yes + inactive, found '$KALSHI_ROW'"
  exit 1
fi

POLY_ACTIVE=$(docker compose exec -T postgres psql -U predge -t -A -c \
  "SELECT is_active FROM markets WHERE external_id = 'verify-f14-over-poly';")
POLY_ACTIVE=$(echo "$POLY_ACTIVE" | tr -d '[:space:]')
if [ "$POLY_ACTIVE" != "t" ] && [ "$POLY_ACTIVE" != "true" ]; then
  echo "Expected overround market still active, found '$POLY_ACTIVE'"
  exit 1
fi

echo "==> [4/7] Signals receive market_resolved_outcome (first-null wins)"
ARB_OUTCOME=$(docker compose exec -T postgres psql -U predge -t -A -c \
  "SELECT market_resolved_outcome FROM signals WHERE id = '22222222-2222-2222-2222-222222222201';")
ARB_OUTCOME=$(echo "$ARB_OUTCOME" | tr -d '[:space:]')
if [ "$ARB_OUTCOME" != "yes" ]; then
  echo "Expected arb signal market_resolved_outcome=yes, found '$ARB_OUTCOME'"
  exit 1
fi

OVER_OUTCOME=$(docker compose exec -T postgres psql -U predge -t -A -c \
  "SELECT market_resolved_outcome FROM signals WHERE id = '22222222-2222-2222-2222-222222222202';")
OVER_OUTCOME=$(echo "$OVER_OUTCOME" | tr -d '[:space:]')
if [ -n "$OVER_OUTCOME" ]; then
  echo "Expected overround signal untouched (different market), found '$OVER_OUTCOME'"
  exit 1
fi

echo "==> [5/7] Conflicting second resolution does not overwrite signal"
docker compose exec -T worker python -c "
from datetime import datetime, timezone
from backend.ingestion.resolution import MarketResolution
from backend.database import async_session
from backend.worker.async_runner import run_async_task
from backend.worker.tasks import _apply_resolutions

async def main():
    async with async_session() as session:
        applied = await _apply_resolutions(session, [
            MarketResolution('kalshi', 'VERIFY-F14-KALSHI', 'no', datetime(2026, 7, 2, tzinfo=timezone.utc)),
        ])
        await session.commit()
    print(f'resolutions_applied={applied}')

run_async_task(main())
" 2>&1 | tee /tmp/verify-f14-conflict.log
grep -q "resolutions_applied=0" /tmp/verify-f14-conflict.log
ARB_OUTCOME=$(docker compose exec -T postgres psql -U predge -t -A -c \
  "SELECT market_resolved_outcome FROM signals WHERE id = '22222222-2222-2222-2222-222222222201';")
ARB_OUTCOME=$(echo "$ARB_OUTCOME" | tr -d '[:space:]')
if [ "$ARB_OUTCOME" != "yes" ]; then
  echo "Expected arb signal to keep yes after conflict, found '$ARB_OUTCOME'"
  exit 1
fi

echo "==> [6/7] Idempotent re-apply skips already-resolved markets"
docker compose exec -T worker python -c "
from datetime import datetime, timezone
from backend.ingestion.resolution import MarketResolution
from backend.database import async_session
from backend.worker.async_runner import run_async_task
from backend.worker.tasks import _apply_resolutions

RESOLVED_AT = datetime(2026, 7, 1, 12, 0, tzinfo=timezone.utc)
FIXTURES = [
    MarketResolution('polymarket', 'verify-f14-poly', 'yes', RESOLVED_AT),
    MarketResolution('kalshi', 'VERIFY-F14-KALSHI', 'yes', RESOLVED_AT),
]

async def main():
    async with async_session() as session:
        applied = await _apply_resolutions(session, FIXTURES)
        await session.commit()
    print(f'resolutions_applied={applied}')

run_async_task(main())
" 2>&1 | tee /tmp/verify-f14-idempotent.log
grep -q "resolutions_applied=0" /tmp/verify-f14-idempotent.log

echo "==> [7/7] fetch_resolutions orchestration completes"
docker compose exec -T worker python -c "
import logging
logging.basicConfig(level=logging.INFO, format='%(message)s')
from backend.worker.async_runner import run_async_task
from backend.worker.tasks import _fetch_resolutions_async

run_async_task(_fetch_resolutions_async())
print('fetch_resolutions_done')
" 2>&1 | tee /tmp/verify-f14-fetch.log
grep -q "fetch_resolutions_done" /tmp/verify-f14-fetch.log
grep -q "\[tasks/fetch_resolutions\] completed" /tmp/verify-f14-fetch.log

RUN_STATUS=$(docker compose exec -T postgres psql -U predge -t -A -c \
  "SELECT status FROM ingestion_runs WHERE run_type = 'resolutions' ORDER BY started_at DESC LIMIT 1;")
RUN_STATUS=$(echo "$RUN_STATUS" | tr -d '[:space:]')
if [ "$RUN_STATUS" != "completed" ]; then
  echo "Expected resolutions ingestion_run completed, found '$RUN_STATUS'"
  exit 1
fi

echo "==> resolution parser self-check"
docker compose exec -T worker python -m backend.ingestion.resolution

echo "==> Restarting beat"
docker compose start beat >/dev/null

echo ""
echo "All Feature 14 verify steps passed."
