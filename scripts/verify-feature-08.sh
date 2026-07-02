#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

if grep -q '^OPENAI_API_KEY=sk-your-openai-key-here' .env 2>/dev/null; then
  echo "Feature 08 verify requires a real OPENAI_API_KEY in .env"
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

echo "==> Clearing data and seeding correlation verify markets"
docker compose exec -T redis redis-cli --scan --pattern 'emb:*' | while read -r key; do
  docker compose exec -T redis redis-cli DEL "$key" >/dev/null
done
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
  (gen_random_uuid(), 'polymarket', 'verify-corr-hit-a', 'verify-corr-hit-a', 'Will the US enter a recession before 2027?', 'economics', true, now(), now()),
  (gen_random_uuid(), 'polymarket', 'verify-corr-hit-b', 'verify-corr-hit-b', 'Will the US enter a recession before 2027?', 'economics', true, now(), now()),
  (gen_random_uuid(), 'polymarket', 'verify-corr-gap-a', 'verify-corr-gap-a', 'Will unemployment rise above 5 percent in 2026?', 'economics', true, now(), now()),
  (gen_random_uuid(), 'polymarket', 'verify-corr-gap-b', 'verify-corr-gap-b', 'Will unemployment rise above 5 percent in 2026?', 'economics', true, now(), now()),
  (gen_random_uuid(), 'polymarket', 'verify-corr-vol-a', 'verify-corr-vol-a', 'Will GDP growth exceed 3 percent in 2026?', 'economics', true, now(), now()),
  (gen_random_uuid(), 'polymarket', 'verify-corr-vol-b', 'verify-corr-vol-b', 'Will GDP growth exceed 3 percent in 2026?', 'economics', true, now(), now());
"

docker compose exec -T postgres psql -U predge -c "
INSERT INTO price_snapshots (id, market_id, yes_price, no_price, volume_24h, liquidity, captured_at)
SELECT gen_random_uuid(), id, 0.4000, 0.6000, 500, 0, now()
FROM markets WHERE external_id = 'verify-corr-hit-a';

INSERT INTO price_snapshots (id, market_id, yes_price, no_price, volume_24h, liquidity, captured_at)
SELECT gen_random_uuid(), id, 0.5500, 0.4500, 500, 0, now()
FROM markets WHERE external_id = 'verify-corr-hit-b';

INSERT INTO price_snapshots (id, market_id, yes_price, no_price, volume_24h, liquidity, captured_at)
SELECT gen_random_uuid(), id, 0.4800, 0.5200, 500, 0, now()
FROM markets WHERE external_id = 'verify-corr-gap-a';

INSERT INTO price_snapshots (id, market_id, yes_price, no_price, volume_24h, liquidity, captured_at)
SELECT gen_random_uuid(), id, 0.5200, 0.4800, 500, 0, now()
FROM markets WHERE external_id = 'verify-corr-gap-b';

INSERT INTO price_snapshots (id, market_id, yes_price, no_price, volume_24h, liquidity, captured_at)
SELECT gen_random_uuid(), id, 0.4000, 0.6000, 50, 0, now()
FROM markets WHERE external_id = 'verify-corr-vol-a';

INSERT INTO price_snapshots (id, market_id, yes_price, no_price, volume_24h, liquidity, captured_at)
SELECT gen_random_uuid(), id, 0.5500, 0.4500, 500, 0, now()
FROM markets WHERE external_id = 'verify-corr-vol-b';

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

run_embed() {
  docker compose exec -T worker python -c "
import logging
logging.basicConfig(level=logging.INFO, format='%(message)s')
from backend.worker.async_runner import run_async_task
from backend.worker.tasks import _embed_new_markets

count = run_async_task(_embed_new_markets())
print(f'embedded={count}')
" 2>&1
}

run_detect() {
  docker compose exec -T -e ENABLE_CORRELATION_DETECTION=true worker python -c "
import logging
logging.basicConfig(level=logging.INFO, format='%(message)s')
from backend.database import async_session
from backend.worker.async_runner import run_async_task
from backend.worker.tasks import _detect_and_persist_correlation_signals

async def main():
    async with async_session() as session:
        count = await _detect_and_persist_correlation_signals(session)
        await session.commit()
    print(f'signals_inserted={count}')

run_async_task(main())
" 2>&1
}

echo "==> [1/7] Embed seeded markets"
run_embed | tee /tmp/verify-f08-embed.log
grep -q "embedded=6" /tmp/verify-f08-embed.log

NULL_COUNT=$(docker compose exec -T postgres psql -U predge -t -A -c \
  "SELECT count(*) FROM markets WHERE embedding IS NULL AND is_active = true;")
NULL_COUNT=$(echo "$NULL_COUNT" | tr -d '[:space:]')
if [ "$NULL_COUNT" != "0" ]; then
  echo "Expected 0 active markets without embeddings, found $NULL_COUNT"
  exit 1
fi

echo "==> [2/7] Detect and persist correlation signal"
run_detect | tee /tmp/verify-f08-detect.log
grep -q "signals_inserted=1" /tmp/verify-f08-detect.log

CORR_COUNT=$(docker compose exec -T postgres psql -U predge -t -A -c \
  "SELECT count(*) FROM signals WHERE type = 'correlation';")
CORR_COUNT=$(echo "$CORR_COUNT" | tr -d '[:space:]')
if [ "$CORR_COUNT" != "1" ]; then
  echo "Expected 1 correlation signal, found $CORR_COUNT"
  exit 1
fi

GAP=$(docker compose exec -T postgres psql -U predge -t -A -c \
  "SELECT gap_pct FROM signals WHERE type = 'correlation' LIMIT 1;")
GAP=$(echo "$GAP" | tr -d '[:space:]')
if [ "$GAP" != "15.0000" ]; then
  echo "Expected gap_pct 15.0000, found $GAP"
  exit 1
fi

STATUS=$(docker compose exec -T postgres psql -U predge -t -A -c \
  "SELECT analysis_status FROM signals WHERE type = 'correlation' LIMIT 1;")
STATUS=$(echo "$STATUS" | tr -d '[:space:]')
if [ "$STATUS" != "skipped" ]; then
  echo "Expected analysis_status skipped (arb-only AI), found $STATUS"
  exit 1
fi

echo "==> [3/7] Signal targets the seeded hit pair on polymarket"
PAIR_OK=$(docker compose exec -T postgres psql -U predge -t -A -c "
SELECT count(*)
FROM signals s
JOIN markets m1 ON s.market_a_id = m1.id
JOIN markets m2 ON s.market_b_id = m2.id
WHERE s.type = 'correlation'
  AND (
    (m1.external_id = 'verify-corr-hit-a' AND m2.external_id = 'verify-corr-hit-b')
    OR (m1.external_id = 'verify-corr-hit-b' AND m2.external_id = 'verify-corr-hit-a')
  );
")
PAIR_OK=$(echo "$PAIR_OK" | tr -d '[:space:]')
if [ "$PAIR_OK" != "1" ]; then
  echo "Expected correlation on verify-corr-hit-a/b, found $PAIR_OK"
  exit 1
fi

echo "==> [4/7] Low-gap pair produces no signal"
EXTRA=$(docker compose exec -T postgres psql -U predge -t -A -c "
SELECT count(*)
FROM signals s
JOIN markets m1 ON s.market_a_id = m1.id
JOIN markets m2 ON s.market_b_id = m2.id
WHERE s.type = 'correlation'
  AND m1.external_id LIKE 'verify-corr-gap-%'
  AND m2.external_id LIKE 'verify-corr-gap-%';
")
EXTRA=$(echo "$EXTRA" | tr -d '[:space:]')
if [ "$EXTRA" != "0" ]; then
  echo "Expected 0 correlation signals for low-gap decoy pair, found $EXTRA"
  exit 1
fi

echo "==> [5/7] Illiquid counterpart pair produces no signal (15% gap, volume 50 vs 500)"
VOL_EXTRA=$(docker compose exec -T postgres psql -U predge -t -A -c "
SELECT count(*)
FROM signals s
JOIN markets m1 ON s.market_a_id = m1.id
JOIN markets m2 ON s.market_b_id = m2.id
WHERE s.type = 'correlation'
  AND m1.external_id LIKE 'verify-corr-vol-%'
  AND m2.external_id LIKE 'verify-corr-vol-%';
")
VOL_EXTRA=$(echo "$VOL_EXTRA" | tr -d '[:space:]')
if [ "$VOL_EXTRA" != "0" ]; then
  echo "Expected 0 correlation signals for illiquid vol decoy pair, found $VOL_EXTRA"
  exit 1
fi

echo "==> [6/7] Deduplication prevents duplicate within 30 minutes"
run_detect | tee /tmp/verify-f08-dedup.log
grep -q "signals_inserted=0" /tmp/verify-f08-dedup.log
CORR_COUNT=$(docker compose exec -T postgres psql -U predge -t -A -c \
  "SELECT count(*) FROM signals WHERE type = 'correlation';")
CORR_COUNT=$(echo "$CORR_COUNT" | tr -d '[:space:]')
if [ "$CORR_COUNT" != "1" ]; then
  echo "Expected dedup to keep 1 correlation signal, found $CORR_COUNT"
  exit 1
fi

echo "==> [7/7] ingest_all orchestration runs correlation detection (skip live fetch)"
docker compose exec -T postgres psql -U predge -c \
  "UPDATE ingestion_runs SET status='failed', error='verify cleanup', completed_at=now()
   WHERE run_type='markets' AND status='running';"
docker compose exec -T postgres psql -U predge -c "DELETE FROM signals;"
docker compose logs worker --tail 0 >/dev/null 2>&1 || true
docker compose exec -T -e ENABLE_CORRELATION_DETECTION=true -e VERIFY_SKIP_MARKET_FETCH=true worker python -c "
import logging
logging.basicConfig(level=logging.INFO, format='%(message)s')
from backend.worker.async_runner import run_async_task
from backend.worker.tasks import _ingest_all_async

run_async_task(_ingest_all_async())
" 2>&1 | tee /tmp/verify-f08-ingest.log
grep -q "\[tasks/ingest_all\] completed" /tmp/verify-f08-ingest.log
grep -q "signals_found=1" /tmp/verify-f08-ingest.log
grep -q "\[tasks/ingest_all\] persisted 1 correlation signals" /tmp/verify-f08-ingest.log

echo "==> Restarting beat"
docker compose start beat >/dev/null

echo ""
echo "All Feature 08 verify steps passed."
