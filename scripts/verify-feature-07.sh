#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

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

echo "==> Clearing data and seeding overround verify markets"
docker compose exec -T postgres psql -U predge -c \
  "TRUNCATE signals, price_snapshots, market_latest_prices, markets, ingestion_runs RESTART IDENTITY CASCADE;"

echo "==> Purging queued Celery tasks from beat startup race"
docker compose exec -T worker celery -A backend.worker.celery_app purge -f >/dev/null
docker compose restart worker >/dev/null
for _ in $(seq 1 60); do
  if docker compose logs worker 2>&1 | tail -30 | grep -q "backend.worker.tasks.ingest_all"; then
    break
  fi
  sleep 1
done

docker compose exec -T postgres psql -U predge -c "
INSERT INTO markets (id, exchange, external_id, slug, question, category, is_active, created_at, updated_at)
VALUES
  (gen_random_uuid(), 'polymarket', 'verify-over-poly-hit', 'verify-over-poly-hit', 'Will inflation exceed 4 percent this year?', 'economics', true, now(), now()),
  (gen_random_uuid(), 'kalshi', 'verify-over-kalshi-miss', 'verify_over_kalshi_miss', 'Will the Fed hold rates steady?', 'economics', true, now(), now());
"

docker compose exec -T postgres psql -U predge -c "
INSERT INTO price_snapshots (id, market_id, yes_price, no_price, volume_24h, liquidity, captured_at)
SELECT gen_random_uuid(), id, 0.5500, 0.5200, 0, 0, now()
FROM markets WHERE external_id = 'verify-over-poly-hit';

INSERT INTO price_snapshots (id, market_id, yes_price, no_price, volume_24h, liquidity, captured_at)
SELECT gen_random_uuid(), id, 0.5000, 0.5000, 0, 0, now()
FROM markets WHERE external_id = 'verify-over-kalshi-miss';

INSERT INTO market_latest_prices (market_id, yes_price, no_price, volume_24h, liquidity, captured_at)
SELECT DISTINCT ON (market_id) market_id, yes_price, no_price, volume_24h, liquidity, captured_at
FROM price_snapshots
ORDER BY market_id, captured_at DESC
ON CONFLICT (market_id) DO UPDATE SET
  yes_price = EXCLUDED.yes_price,
  no_price = EXCLUDED.no_price,
  volume_24h = EXCLUDED.volume_24h,
  liquidity = EXCLUDED.liquidity,
  captured_at = EXCLUDED.captured_at;
"

run_detect() {
  docker compose exec -T worker python -c "
import logging
logging.basicConfig(level=logging.INFO, format='%(message)s')
from backend.database import async_session
from backend.worker.async_runner import run_async_task
from backend.worker.tasks import _detect_and_persist_overround_signals

async def main():
    async with async_session() as session:
        count = await _detect_and_persist_overround_signals(session)
        await session.commit()
    print(f'signals_inserted={count}')

run_async_task(main())
" 2>&1
}

echo "==> [1/5] Detect and persist overround signal"
run_detect | tee /tmp/verify-f07-detect.log
grep -q "signals_inserted=1" /tmp/verify-f07-detect.log

OVER_COUNT=$(docker compose exec -T postgres psql -U predge -t -A -c \
  "SELECT count(*) FROM signals WHERE type = 'overround';")
OVER_COUNT=$(echo "$OVER_COUNT" | tr -d '[:space:]')
if [ "$OVER_COUNT" != "1" ]; then
  echo "Expected 1 overround signal, found $OVER_COUNT"
  exit 1
fi

GAP=$(docker compose exec -T postgres psql -U predge -t -A -c \
  "SELECT gap_pct FROM signals WHERE type = 'overround' LIMIT 1;")
GAP=$(echo "$GAP" | tr -d '[:space:]')
if [ "$GAP" != "7.0000" ]; then
  echo "Expected gap_pct 7.0000, found $GAP"
  exit 1
fi

SIDE=$(docker compose exec -T postgres psql -U predge -t -A -c \
  "SELECT overpriced_side FROM signals WHERE type = 'overround' LIMIT 1;")
SIDE=$(echo "$SIDE" | tr -d '[:space:]')
if [ "$SIDE" != "yes" ]; then
  echo "Expected overpriced_side yes, found $SIDE"
  exit 1
fi

STATUS=$(docker compose exec -T postgres psql -U predge -t -A -c \
  "SELECT analysis_status FROM signals WHERE type = 'overround' LIMIT 1;")
STATUS=$(echo "$STATUS" | tr -d '[:space:]')
if [ "$STATUS" != "pending" ]; then
  echo "Expected analysis_status pending, found $STATUS"
  exit 1
fi

echo "==> [2/5] Signal targets the overround market only"
MARKET_OK=$(docker compose exec -T postgres psql -U predge -t -A -c "
SELECT count(*)
FROM signals s
JOIN markets m ON s.market_a_id = m.id
WHERE s.type = 'overround'
  AND m.external_id = 'verify-over-poly-hit'
  AND s.market_b_id IS NULL;
")
MARKET_OK=$(echo "$MARKET_OK" | tr -d '[:space:]')
if [ "$MARKET_OK" != "1" ]; then
  echo "Expected overround on verify-over-poly-hit, found $MARKET_OK"
  exit 1
fi

echo "==> [3/5] Normal market (yes+no=1.0) produces no signal"
DECOY_COUNT=$(docker compose exec -T postgres psql -U predge -t -A -c "
SELECT count(*)
FROM signals s
JOIN markets m ON s.market_a_id = m.id
WHERE m.external_id = 'verify-over-kalshi-miss';
")
DECOY_COUNT=$(echo "$DECOY_COUNT" | tr -d '[:space:]')
if [ "$DECOY_COUNT" != "0" ]; then
  echo "Expected 0 signals for fair-priced decoy market, found $DECOY_COUNT"
  exit 1
fi

echo "==> [4/5] Deduplication prevents duplicate within 30 minutes"
run_detect | tee /tmp/verify-f07-dedup.log
grep -q "signals_inserted=0" /tmp/verify-f07-dedup.log
OVER_COUNT=$(docker compose exec -T postgres psql -U predge -t -A -c \
  "SELECT count(*) FROM signals WHERE type = 'overround';")
OVER_COUNT=$(echo "$OVER_COUNT" | tr -d '[:space:]')
if [ "$OVER_COUNT" != "1" ]; then
  echo "Expected dedup to keep 1 overround signal, found $OVER_COUNT"
  exit 1
fi

echo "==> [5/5] ingest_all orchestration runs overround detection (skip live fetch)"
docker compose exec -T postgres psql -U predge -c \
  "UPDATE ingestion_runs SET status='failed', error='verify cleanup', completed_at=now()
   WHERE run_type='markets' AND status='running';"
docker compose exec -T postgres psql -U predge -c "DELETE FROM signals;"
docker compose logs worker --tail 0 >/dev/null 2>&1 || true
docker compose exec -T -e VERIFY_SKIP_MARKET_FETCH=true worker python -c "
import logging
logging.basicConfig(level=logging.INFO, format='%(message)s')
from backend.worker.async_runner import run_async_task
from backend.worker.tasks import _ingest_all_async

run_async_task(_ingest_all_async())
" 2>&1 | tee /tmp/verify-f07-ingest.log
grep -q "\[tasks/ingest_all\] completed" /tmp/verify-f07-ingest.log
grep -q "signals_found=1" /tmp/verify-f07-ingest.log
grep -q "\[tasks/ingest_all\] persisted 1 overround signals" /tmp/verify-f07-ingest.log

echo "==> Restarting beat"
docker compose start beat >/dev/null

echo ""
echo "All Feature 07 verify steps passed."
