#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

if grep -q '^OPENAI_API_KEY=sk-your-openai-key-here' .env 2>/dev/null; then
  echo "Feature 05 verify requires a real OPENAI_API_KEY in .env"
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

echo "==> Clearing embedding cache and seeding a small verify market set"
docker compose exec -T redis redis-cli --scan --pattern 'emb:*' | while read -r key; do
  docker compose exec -T redis redis-cli DEL "$key" >/dev/null
done
docker compose exec -T postgres psql -U predge -c \
  "TRUNCATE price_snapshots, market_latest_prices, markets, ingestion_runs RESTART IDENTITY CASCADE;"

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
  (gen_random_uuid(), 'polymarket', 'verify-1', 'verify-1', 'Will the Fed cut rates in 2026?', 'economics', true, now(), now()),
  (gen_random_uuid(), 'polymarket', 'verify-2', 'verify-2', 'Will Bitcoin reach 150k in 2026?', 'crypto', true, now(), now()),
  (gen_random_uuid(), 'kalshi', 'verify-3', 'verify_3', 'Will the Democrats win the 2028 presidential election?', 'politics', true, now(), now()),
  (gen_random_uuid(), 'kalshi', 'verify-4', 'verify_4', 'Will the NBA champion come from the Western Conference?', 'sports', true, now(), now()),
  (gen_random_uuid(), 'polymarket', 'verify-5', 'verify-5', 'Will inflation fall below 2 percent this year?', 'economics', true, now(), now());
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

echo "==> Stopping beat to avoid concurrent ingest during verify"
docker compose stop beat >/dev/null

echo "==> [1/6] Embed seeded markets (no full exchange ingest)"
run_embed | tee /tmp/verify-f05-embed.log
grep -q "embedded=5" /tmp/verify-f05-embed.log

NULL_COUNT=$(docker compose exec -T postgres psql -U predge -t -A -c \
  "SELECT count(*) FROM markets WHERE embedding IS NULL AND is_active = true;")
NULL_COUNT=$(echo "$NULL_COUNT" | tr -d '[:space:]')
if [ "$NULL_COUNT" != "0" ]; then
  echo "Expected 0 active markets without embeddings, found $NULL_COUNT"
  exit 1
fi

MARKET_COUNT=$(docker compose exec -T postgres psql -U predge -t -A -c \
  "SELECT count(*) FROM markets WHERE is_active = true;")
MARKET_COUNT=$(echo "$MARKET_COUNT" | tr -d '[:space:]')
CACHE_COUNT=$(docker compose exec -T redis redis-cli --scan --pattern 'emb:*' | wc -l | tr -d '[:space:]')
if [ "$CACHE_COUNT" -lt "$MARKET_COUNT" ]; then
  echo "Expected at least $MARKET_COUNT Redis emb:* keys, found $CACHE_COUNT"
  exit 1
fi

DIM=$(docker compose exec -T postgres psql -U predge -t -A -c \
  "SELECT vector_dims(embedding) FROM markets WHERE embedding IS NOT NULL LIMIT 1;")
DIM=$(echo "$DIM" | tr -d '[:space:]')
if [ "$DIM" != "1536" ]; then
  echo "Expected embedding dimension 1536, found $DIM"
  exit 1
fi

echo "==> [2/6] Cache hit when re-embedding a market with NULL embedding"
SAMPLE=$(docker compose exec -T postgres psql -U predge -t -A -c \
  "SELECT id FROM markets WHERE embedding IS NOT NULL LIMIT 1;")
SAMPLE_ID=$(echo "$SAMPLE" | tr -d '[:space:]')
docker compose exec -T postgres psql -U predge -c \
  "UPDATE markets SET embedding = NULL WHERE id = '$SAMPLE_ID';"
run_embed | tee /tmp/verify-f05-cache-hit.log
if ! grep -q "\[embedder\] cache: 1 hits, 0 misses" /tmp/verify-f05-cache-hit.log; then
  echo "Expected cache hit log for re-embedded market"
  cat /tmp/verify-f05-cache-hit.log
  exit 1
fi

echo "==> [3/6] Cache miss after deleting Redis key forces re-embed"
CACHE_KEY=$(docker compose exec -T worker python -c "
import asyncio, hashlib
from uuid import UUID
from backend.database import async_session
from backend.models.market import Market

async def main():
    async with async_session() as session:
        market = await session.get(Market, UUID('$SAMPLE_ID'))
        print(f'emb:{hashlib.sha256(market.question.encode()).hexdigest()}')

asyncio.run(main())
" | tr -d '[:space:]')
docker compose exec -T redis redis-cli DEL "$CACHE_KEY" >/dev/null
docker compose exec -T postgres psql -U predge -c \
  "UPDATE markets SET embedding = NULL WHERE id = '$SAMPLE_ID';"
run_embed | tee /tmp/verify-f05-cache-miss.log
if ! grep -q "\[embedder\] cache: 0 hits, 1 misses" /tmp/verify-f05-cache-miss.log; then
  echo "Expected cache miss log after Redis key deletion"
  cat /tmp/verify-f05-cache-miss.log
  exit 1
fi

echo "==> [4/6] All active markets still have embeddings"
NULL_COUNT=$(docker compose exec -T postgres psql -U predge -t -A -c \
  "SELECT count(*) FROM markets WHERE embedding IS NULL AND is_active = true;")
NULL_COUNT=$(echo "$NULL_COUNT" | tr -d '[:space:]')
if [ "$NULL_COUNT" != "0" ]; then
  echo "Expected 0 active markets without embeddings, found $NULL_COUNT"
  exit 1
fi

echo "==> [5/6] Per-ingest embedding cap is configured"
docker compose exec -T worker python -c "
from backend.config import settings
assert settings.EMBEDDINGS_PER_INGEST_LIMIT >= 0
print(f'embeddings_per_ingest_limit={settings.EMBEDDINGS_PER_INGEST_LIMIT}')
"

echo "==> [6/6] ingest_all orchestration embeds NULL markets (skip live fetch)"
docker compose exec -T postgres psql -U predge -c \
  "UPDATE ingestion_runs SET status='failed', error='verify cleanup', completed_at=now()
   WHERE run_type='markets' AND status='running';"
docker compose exec -T postgres psql -U predge -c \
  "UPDATE markets SET embedding = NULL WHERE external_id IN ('verify-1', 'verify-2');"
docker compose logs worker --tail 0 >/dev/null 2>&1 || true
docker compose exec -T -e VERIFY_SKIP_MARKET_FETCH=true worker python -c "
import logging
logging.basicConfig(level=logging.INFO, format='%(message)s')
from backend.worker.async_runner import run_async_task
from backend.worker.tasks import _ingest_all_async

run_async_task(_ingest_all_async())
" 2>&1 | tee /tmp/verify-f05-ingest.log
grep -q "\[tasks/ingest_all\] completed" /tmp/verify-f05-ingest.log
if grep -q "\[tasks/ingest_all\] skipped" /tmp/verify-f05-ingest.log; then
  echo "ingest_all was skipped — stale ingestion run still active"
  cat /tmp/verify-f05-ingest.log
  exit 1
fi
grep -q "\[tasks/ingest_all\] embedded 2 new markets" /tmp/verify-f05-ingest.log
EMBED_COUNT=$(docker compose exec -T postgres psql -U predge -t -A -c \
  "SELECT count(*) FROM markets WHERE external_id IN ('verify-1', 'verify-2') AND embedding IS NOT NULL;")
EMBED_COUNT=$(echo "$EMBED_COUNT" | tr -d '[:space:]')
if [ "$EMBED_COUNT" != "2" ]; then
  echo "Expected 2 re-embedded verify markets, found $EMBED_COUNT"
  exit 1
fi

echo "==> Restarting beat"
docker compose start beat >/dev/null

echo ""
echo "All Feature 05 verify steps passed."
