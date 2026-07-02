#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

echo "==> Building and starting services..."
docker compose up --build -d
docker compose stop beat >/dev/null

echo "==> Waiting for worker to register tasks..."
WORKER_READY=0
for _ in $(seq 1 90); do
  if docker compose logs worker 2>&1 | grep -q "backend.worker.tasks.track_outcomes"; then
    WORKER_READY=1
    break
  fi
  sleep 1
done

if [ "$WORKER_READY" != "1" ]; then
  echo "Expected track_outcomes registered in worker output"
  docker compose logs worker 2>&1 | tail -40
  exit 1
fi

echo "==> Purging queued Celery tasks from beat startup race"
docker compose exec -T worker celery -A backend.worker.celery_app purge -f >/dev/null
docker compose restart worker >/dev/null
WORKER_READY=0
for _ in $(seq 1 90); do
  if docker compose logs worker 2>&1 | grep -q "backend.worker.tasks.track_outcomes"; then
    WORKER_READY=1
    break
  fi
  sleep 1
done
if [ "$WORKER_READY" != "1" ]; then
  echo "Expected track_outcomes registered after worker restart"
  docker compose logs worker 2>&1 | tail -40
  exit 1
fi

echo "==> Clearing verify data"
docker compose stop worker >/dev/null 2>&1 || true
docker compose exec -T postgres psql -U predge -c \
  "TRUNCATE signal_outcomes, signals, market_latest_prices, price_snapshots, markets, ingestion_runs RESTART IDENTITY CASCADE;"

echo "==> [1/6] Seed markets, prices, and signals"
docker compose exec -T postgres psql -U predge -c "
INSERT INTO markets (id, exchange, external_id, slug, question, category, is_active, created_at, updated_at)
VALUES
  ('11111111-1111-1111-1111-111111111101', 'polymarket', 'verify-f13-poly-a', 'verify-f13-poly-a', 'Will CPI exceed 4 percent in 2026?', 'economics', true, now(), now()),
  ('11111111-1111-1111-1111-111111111102', 'kalshi', 'verify-f13-kalshi-a', 'verify-f13-kalshi-a', 'CPI above 4 percent in 2026?', 'economics', true, now(), now()),
  ('11111111-1111-1111-1111-111111111103', 'polymarket', 'verify-f13-poly-b', 'verify-f13-poly-b', 'Will unemployment fall below 4 percent?', 'economics', true, now(), now()),
  ('11111111-1111-1111-1111-111111111104', 'kalshi', 'verify-f13-kalshi-b', 'verify-f13-kalshi-b', 'Unemployment below 4 percent?', 'economics', true, now(), now()),
  ('11111111-1111-1111-1111-111111111105', 'polymarket', 'verify-f13-over-poly', 'verify-f13-over-poly', 'Will inflation exceed 5 percent?', 'economics', true, now(), now());

INSERT INTO market_latest_prices (market_id, yes_price, no_price, volume_24h, liquidity, captured_at)
VALUES
  ('11111111-1111-1111-1111-111111111101', 0.6000, 0.4000, 1000, 0, now()),
  ('11111111-1111-1111-1111-111111111102', 0.4500, 0.5500, 1000, 0, now()),
  ('11111111-1111-1111-1111-111111111103', 0.6000, 0.4000, 1000, 0, now()),
  ('11111111-1111-1111-1111-111111111104', 0.5950, 0.4050, 1000, 0, now()),
  ('11111111-1111-1111-1111-111111111105', 0.5500, 0.5200, 1000, 0, now());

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
    now() - interval '2 hours'
  ),
  (
    '22222222-2222-2222-2222-222222222202',
    'correlation',
    '11111111-1111-1111-1111-111111111103',
    '11111111-1111-1111-1111-111111111104',
    0.6000, 0.4500, 15.0000, NULL, 'complete',
    now() - interval '25 hours'
  ),
  (
    '22222222-2222-2222-2222-222222222203',
    'overround',
    '11111111-1111-1111-1111-111111111105',
    NULL,
    0.5500, NULL, 7.0000, NULL, 'complete',
    now() - interval '3 hours'
  );
"

echo "==> Starting worker for outcome tracking"
docker compose start worker >/dev/null
sleep 5

echo "==> [2/6] Run track_outcomes task"
docker compose exec -T postgres psql -U predge -c \
  "UPDATE ingestion_runs SET status='failed', error='verify cleanup', completed_at=now()
   WHERE run_type='outcomes' AND status='running';"
docker compose exec -T worker python -c "
import logging
logging.basicConfig(level=logging.INFO, format='%(message)s')
from backend.worker.async_runner import run_async_task
from backend.worker.tasks import _track_outcomes_async

run_async_task(_track_outcomes_async())
print('track_outcomes_done')
" 2>&1 | tee /tmp/verify-f13-track.log
grep -q "track_outcomes_done" /tmp/verify-f13-track.log
grep -q "\[tasks/track_outcomes\] completed" /tmp/verify-f13-track.log

echo "==> [3/6] 2h arb signal gets gap_at_1h only"
GAP_1H=$(docker compose exec -T postgres psql -U predge -t -A -c \
  "SELECT gap_at_1h FROM signal_outcomes WHERE signal_id = '22222222-2222-2222-2222-222222222201';")
GAP_1H=$(echo "$GAP_1H" | tr -d '[:space:]')
if [ "$GAP_1H" != "15.0000" ]; then
  echo "Expected gap_at_1h 15.0000 for 2h arb signal, found '$GAP_1H'"
  exit 1
fi

GAP_4H=$(docker compose exec -T postgres psql -U predge -t -A -c \
  "SELECT gap_at_4h FROM signal_outcomes WHERE signal_id = '22222222-2222-2222-2222-222222222201';")
GAP_4H=$(echo "$GAP_4H" | tr -d '[:space:]')
if [ -n "$GAP_4H" ]; then
  echo "Expected gap_at_4h null for 2h arb signal, found '$GAP_4H'"
  exit 1
fi

ARB_STATUS=$(docker compose exec -T postgres psql -U predge -t -A -c \
  "SELECT outcome_status FROM signals WHERE id = '22222222-2222-2222-2222-222222222201';")
ARB_STATUS=$(echo "$ARB_STATUS" | tr -d '[:space:]')
if [ -n "$ARB_STATUS" ]; then
  echo "Expected null outcome_status for 2h arb signal, found '$ARB_STATUS'"
  exit 1
fi

echo "==> [4/6] 25h correlation signal gets all windows + closed outcome_status"
for COL in gap_at_1h gap_at_4h gap_at_24h; do
  VAL=$(docker compose exec -T postgres psql -U predge -t -A -c \
    "SELECT $COL FROM signal_outcomes WHERE signal_id = '22222222-2222-2222-2222-222222222202';")
  VAL=$(echo "$VAL" | tr -d '[:space:]')
  if [ "$VAL" != "0.5000" ]; then
    echo "Expected $COL 0.5000 for 25h correlation signal, found '$VAL'"
    exit 1
  fi
done

CORR_STATUS=$(docker compose exec -T postgres psql -U predge -t -A -c \
  "SELECT outcome_status FROM signals WHERE id = '22222222-2222-2222-2222-222222222202';")
CORR_STATUS=$(echo "$CORR_STATUS" | tr -d '[:space:]')
if [ "$CORR_STATUS" != "closed" ]; then
  echo "Expected outcome_status closed for narrowed-to-sub-1% gap, found '$CORR_STATUS'"
  exit 1
fi

echo "==> [5/6] Overround signal is ignored"
OVER_OUTCOMES=$(docker compose exec -T postgres psql -U predge -t -A -c \
  "SELECT count(*) FROM signal_outcomes WHERE signal_id = '22222222-2222-2222-2222-222222222203';")
OVER_OUTCOMES=$(echo "$OVER_OUTCOMES" | tr -d '[:space:]')
if [ "$OVER_OUTCOMES" != "0" ]; then
  echo "Expected 0 signal_outcomes rows for overround signal, found $OVER_OUTCOMES"
  exit 1
fi

echo "==> [6/6] ingestion_run records outcomes_tracked"
TRACKED=$(docker compose exec -T postgres psql -U predge -t -A -c \
  "SELECT outcomes_tracked FROM ingestion_runs WHERE run_type = 'outcomes' ORDER BY started_at DESC LIMIT 1;")
TRACKED=$(echo "$TRACKED" | tr -d '[:space:]')
if [ "$TRACKED" != "4" ]; then
  echo "Expected outcomes_tracked=4 (1h+4h+24h for correlation + 1h for arb), found $TRACKED"
  exit 1
fi

echo "==> outcome_tracker self-check"
docker compose exec -T worker python -m backend.learning.outcome_tracker

echo "==> Restarting beat"
docker compose start beat >/dev/null

echo ""
echo "All Feature 13 verify steps passed."
