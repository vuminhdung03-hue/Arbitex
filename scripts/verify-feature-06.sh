#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

if grep -q '^OPENAI_API_KEY=sk-your-openai-key-here' .env 2>/dev/null; then
  echo "Feature 06 verify requires a real OPENAI_API_KEY in .env"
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

echo "==> Clearing data and seeding arb verify markets"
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
  (gen_random_uuid(), 'polymarket', 'verify-arb-poly-match', 'verify-arb-poly-match', 'Will the Federal Reserve cut interest rates in June 2026?', 'economics', true, now(), now()),
  (gen_random_uuid(), 'kalshi', 'verify-arb-kalshi-match', 'verify_arb_kalshi_match', 'Will the Federal Reserve cut interest rates in June 2026?', 'economics', true, now(), now()),
  (gen_random_uuid(), 'polymarket', 'verify-arb-poly-decoy', 'verify-arb-poly-decoy', 'Will Bitcoin reach 200k in 2026?', 'crypto', true, now(), now()),
  (gen_random_uuid(), 'kalshi', 'verify-arb-kalshi-decoy', 'verify_arb_kalshi_decoy', 'Will the NBA champion be from the East?', 'sports', true, now(), now());
"

docker compose exec -T postgres psql -U predge -c "
INSERT INTO price_snapshots (id, market_id, yes_price, no_price, volume_24h, liquidity, captured_at)
SELECT gen_random_uuid(), id, 0.6000, 0.4000, 100, 0, now()
FROM markets WHERE external_id = 'verify-arb-poly-match';

INSERT INTO price_snapshots (id, market_id, yes_price, no_price, volume_24h, liquidity, captured_at)
SELECT gen_random_uuid(), id, 0.4500, 0.5500, 100, 0, now()
FROM markets WHERE external_id = 'verify-arb-kalshi-match';

INSERT INTO price_snapshots (id, market_id, yes_price, no_price, volume_24h, liquidity, captured_at)
SELECT gen_random_uuid(), id, 0.5000, 0.5000, 100, 0, now()
FROM markets WHERE external_id = 'verify-arb-poly-decoy';

INSERT INTO price_snapshots (id, market_id, yes_price, no_price, volume_24h, liquidity, captured_at)
SELECT gen_random_uuid(), id, 0.4800, 0.5200, 100, 0, now()
FROM markets WHERE external_id = 'verify-arb-kalshi-decoy';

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
  docker compose exec -T worker python -c "
import logging
logging.basicConfig(level=logging.INFO, format='%(message)s')
from backend.database import async_session
from backend.worker.async_runner import run_async_task
from backend.worker.tasks import _detect_and_persist_arb_signals

async def main():
    async with async_session() as session:
        count = await _detect_and_persist_arb_signals(session)
        await session.commit()
    print(f'signals_inserted={count}')

run_async_task(main())
" 2>&1
}

echo "==> [1/5] Embed seeded markets"
run_embed | tee /tmp/verify-f06-embed.log
grep -q "embedded=4" /tmp/verify-f06-embed.log

NULL_COUNT=$(docker compose exec -T postgres psql -U predge -t -A -c \
  "SELECT count(*) FROM markets WHERE embedding IS NULL AND is_active = true;")
NULL_COUNT=$(echo "$NULL_COUNT" | tr -d '[:space:]')
if [ "$NULL_COUNT" != "0" ]; then
  echo "Expected 0 active markets without embeddings, found $NULL_COUNT"
  exit 1
fi

echo "==> [2/5] Detect and persist arb signal"
run_detect | tee /tmp/verify-f06-detect.log
grep -q "signals_inserted=1" /tmp/verify-f06-detect.log

ARB_COUNT=$(docker compose exec -T postgres psql -U predge -t -A -c \
  "SELECT count(*) FROM signals WHERE type = 'arb';")
ARB_COUNT=$(echo "$ARB_COUNT" | tr -d '[:space:]')
if [ "$ARB_COUNT" != "1" ]; then
  echo "Expected 1 arb signal, found $ARB_COUNT"
  exit 1
fi

GAP=$(docker compose exec -T postgres psql -U predge -t -A -c \
  "SELECT gap_pct FROM signals WHERE type = 'arb' LIMIT 1;")
GAP=$(echo "$GAP" | tr -d '[:space:]')
if [ "$GAP" != "15.0000" ]; then
  echo "Expected gap_pct 15.0000, found $GAP"
  exit 1
fi

STATUS=$(docker compose exec -T postgres psql -U predge -t -A -c \
  "SELECT analysis_status FROM signals WHERE type = 'arb' LIMIT 1;")
STATUS=$(echo "$STATUS" | tr -d '[:space:]')
if [ "$STATUS" != "pending" ]; then
  echo "Expected analysis_status pending, found $STATUS"
  exit 1
fi

echo "==> [3/5] Matched pair uses seeded polymarket + kalshi markets"
PAIR_OK=$(docker compose exec -T postgres psql -U predge -t -A -c "
SELECT count(*)
FROM signals s
JOIN markets m1 ON s.market_a_id = m1.id
JOIN markets m2 ON s.market_b_id = m2.id
WHERE s.type = 'arb'
  AND m1.external_id = 'verify-arb-poly-match'
  AND m2.external_id = 'verify-arb-kalshi-match';
")
PAIR_OK=$(echo "$PAIR_OK" | tr -d '[:space:]')
if [ "$PAIR_OK" != "1" ]; then
  echo "Expected arb signal on verify match pair, found $PAIR_OK"
  exit 1
fi

echo "==> [4/5] Deduplication prevents duplicate within 30 minutes"
run_detect | tee /tmp/verify-f06-dedup.log
grep -q "signals_inserted=0" /tmp/verify-f06-dedup.log
ARB_COUNT=$(docker compose exec -T postgres psql -U predge -t -A -c \
  "SELECT count(*) FROM signals WHERE type = 'arb';")
ARB_COUNT=$(echo "$ARB_COUNT" | tr -d '[:space:]')
if [ "$ARB_COUNT" != "1" ]; then
  echo "Expected dedup to keep 1 arb signal, found $ARB_COUNT"
  exit 1
fi

echo "==> [5/5] ingest_all orchestration runs arb detection (skip live fetch)"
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
" 2>&1 | tee /tmp/verify-f06-ingest.log
grep -q "\[tasks/ingest_all\] completed" /tmp/verify-f06-ingest.log
grep -q "signals_found=1" /tmp/verify-f06-ingest.log

echo "==> Restarting beat"
docker compose start beat >/dev/null

echo ""
echo "All Feature 06 verify steps passed."
