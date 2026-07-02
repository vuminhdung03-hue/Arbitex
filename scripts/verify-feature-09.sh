#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

if grep -q '^OPENAI_API_KEY=sk-your-openai-key-here' .env 2>/dev/null; then
  echo "Feature 09 verify requires a real OPENAI_API_KEY in .env"
  exit 1
fi

if grep -q '^GUARDIAN_API_KEY=your-guardian-api-key-here' .env 2>/dev/null; then
  echo "Feature 09 verify requires a real GUARDIAN_API_KEY in .env"
  exit 1
fi

echo "==> Building and starting services..."
docker compose up --build -d
docker compose stop beat >/dev/null

echo "==> Waiting for worker to register tasks..."
for _ in $(seq 1 90); do
  if docker compose logs worker 2>&1 | tail -30 | grep -q "backend.worker.tasks.ingest_news"; then
    break
  fi
  sleep 1
done

echo "==> Clearing news data"
docker compose exec -T postgres psql -U predge -c \
  "TRUNCATE news_articles, ingestion_runs RESTART IDENTITY CASCADE;"

echo "==> Purging queued Celery tasks from beat startup race"
docker compose exec -T worker celery -A backend.worker.celery_app purge -f >/dev/null
docker compose restart worker >/dev/null
for _ in $(seq 1 90); do
  if docker compose logs worker 2>&1 | tail -30 | grep -q "backend.worker.tasks.ingest_news"; then
    break
  fi
  sleep 1
done

run_ingest_news() {
  docker compose exec -T worker python -c "
import logging
logging.basicConfig(level=logging.INFO, format='%(message)s')
from backend.worker.async_runner import run_async_task
from backend.worker.tasks import _ingest_news_async

run_async_task(_ingest_news_async())
" 2>&1
}

echo "==> [1/7] First ingest_news run fetches and embeds articles"
run_ingest_news | tee /tmp/verify-f09-run1.log
grep -q "\[tasks/ingest_news\] completed" /tmp/verify-f09-run1.log

FIRST_COUNT=$(docker compose exec -T postgres psql -U predge -t -A -c \
  "SELECT count(*) FROM news_articles;")
FIRST_COUNT=$(echo "$FIRST_COUNT" | tr -d '[:space:]')
if [ "$FIRST_COUNT" -lt 50 ]; then
  echo "Expected at least 50 news articles on first run, found $FIRST_COUNT"
  exit 1
fi

echo "==> [2/7] All articles have embeddings"
NULL_EMBED=$(docker compose exec -T postgres psql -U predge -t -A -c \
  "SELECT count(*) FROM news_articles WHERE embedding IS NULL;")
NULL_EMBED=$(echo "$NULL_EMBED" | tr -d '[:space:]')
if [ "$NULL_EMBED" != "0" ]; then
  echo "Expected 0 articles without embeddings, found $NULL_EMBED"
  exit 1
fi

echo "==> [3/7] Multiple sources contributed"
SOURCE_COUNT=$(docker compose exec -T postgres psql -U predge -t -A -c \
  "SELECT count(DISTINCT source) FROM news_articles;")
SOURCE_COUNT=$(echo "$SOURCE_COUNT" | tr -d '[:space:]')
if [ "$SOURCE_COUNT" -lt 3 ]; then
  echo "Expected at least 3 distinct sources, found $SOURCE_COUNT"
  exit 1
fi

echo "==> [4/7] Reddit posts stored via RSS"
REDDIT_COUNT=$(docker compose exec -T postgres psql -U predge -t -A -c \
  "SELECT count(*) FROM news_articles WHERE source LIKE 'r/%';")
REDDIT_COUNT=$(echo "$REDDIT_COUNT" | tr -d '[:space:]')
if [ "$REDDIT_COUNT" -lt 1 ]; then
  echo "Expected at least 1 Reddit article from RSS, found $REDDIT_COUNT"
  exit 1
fi

echo "==> [5/7] ingestion_run records completed news run"
RUN_STATUS=$(docker compose exec -T postgres psql -U predge -t -A -c \
  "SELECT status FROM ingestion_runs WHERE run_type='news' ORDER BY started_at DESC LIMIT 1;")
RUN_STATUS=$(echo "$RUN_STATUS" | tr -d '[:space:]')
if [ "$RUN_STATUS" != "completed" ]; then
  echo "Expected completed news ingestion_run, found $RUN_STATUS"
  exit 1
fi

echo "==> [6/7] Second run deduplicates by URL (no doubling)"
run_ingest_news | tee /tmp/verify-f09-run2.log
grep -q "\[tasks/ingest_news\] completed" /tmp/verify-f09-run2.log

SECOND_COUNT=$(docker compose exec -T postgres psql -U predge -t -A -c \
  "SELECT count(*) FROM news_articles;")
SECOND_COUNT=$(echo "$SECOND_COUNT" | tr -d '[:space:]')
DOUBLE_THRESHOLD=$((FIRST_COUNT * 2))
if [ "$SECOND_COUNT" -ge "$DOUBLE_THRESHOLD" ]; then
  echo "Expected dedup to prevent doubling; first=$FIRST_COUNT second=$SECOND_COUNT"
  exit 1
fi
SECOND_INSERTED=$(grep "\[tasks/ingest_news\] completed" /tmp/verify-f09-run2.log | tail -1 \
  | sed -E 's/.*inserted=([0-9]+).*/\1/')
if [ "$SECOND_INSERTED" -gt $((FIRST_COUNT / 2)) ]; then
  echo "Expected few new inserts on second run, got inserted=$SECOND_INSERTED"
  exit 1
fi

echo "==> [7/7] Embeddings cached in Redis after first run"
CACHE_KEYS=$(docker compose exec -T redis redis-cli --scan --pattern 'emb:*' | wc -l | tr -d '[:space:]')
if [ "$CACHE_KEYS" -lt 10 ]; then
  echo "Expected Redis emb:* keys after first ingest, found $CACHE_KEYS"
  exit 1
fi
if [ "$SECOND_INSERTED" -gt 0 ] && ! grep -q "\[embedder\] cache:.*hits" /tmp/verify-f09-run2.log; then
  echo "Expected embedder cache hits when second run inserts new articles"
  cat /tmp/verify-f09-run2.log
  exit 1
fi

echo "==> Restarting beat"
docker compose start beat >/dev/null

echo ""
echo "All Feature 09 verify steps passed."
