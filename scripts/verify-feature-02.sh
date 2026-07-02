#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

echo "==> Building and starting services..."
docker compose up --build -d

echo "==> Waiting for backend..."
for _ in $(seq 1 60); do
  if curl -sf localhost:8000/health >/dev/null 2>&1; then
    break
  fi
  sleep 1
done

echo "==> [1/5] Backend migration log"
docker compose logs backend 2>&1 | tail -50 | grep -q "Running alembic upgrade head"

echo "==> [2/5] All 7 tables exist"
TABLE_COUNT=$(docker compose exec -T postgres psql -U predge -t -c \
  "SELECT count(*) FROM information_schema.tables WHERE table_schema = 'public' AND table_type = 'BASE TABLE';")
TABLE_COUNT=$(echo "$TABLE_COUNT" | tr -d ' ')
if [ "$TABLE_COUNT" -lt 7 ]; then
  echo "Expected at least 7 tables, found $TABLE_COUNT"
  docker compose exec -T postgres psql -U predge -c "\dt"
  exit 1
fi
docker compose exec -T postgres psql -U predge -c "\dt"

echo "==> [3/5] markets.embedding is vector(1536)"
docker compose exec -T postgres psql -U predge -c "\d markets" | grep -q "embedding.*vector(1536)"

echo "==> [4/5] HNSW indexes on embedding columns"
docker compose exec -T postgres psql -U predge -c "\di" | grep -E "markets_embedding_hnsw_idx|news_articles_embedding_hnsw_idx"

echo "==> [5/5] Second startup is a no-op (restart backend)"
REVISION_BEFORE=$(docker compose exec -T postgres psql -U predge -t -A -c "SELECT version_num FROM alembic_version;")
docker compose restart backend
sleep 5
for _ in $(seq 1 30); do
  if curl -sf localhost:8000/health >/dev/null 2>&1; then
    break
  fi
  sleep 1
done
REVISION_AFTER=$(docker compose exec -T postgres psql -U predge -t -A -c "SELECT version_num FROM alembic_version;")
if [ "$REVISION_BEFORE" != "$REVISION_AFTER" ]; then
  echo "Alembic version changed on restart: $REVISION_BEFORE -> $REVISION_AFTER"
  exit 1
fi
RECENT_LOGS=$(docker compose logs backend 2>&1 | tail -15)
if ! echo "$RECENT_LOGS" | grep -q "Running alembic upgrade head"; then
  echo "Missing alembic upgrade log on restart"
  echo "$RECENT_LOGS"
  exit 1
fi
if echo "$RECENT_LOGS" | grep -q "Running upgrade"; then
  echo "Unexpected migration upgrade applied on restart"
  echo "$RECENT_LOGS"
  exit 1
fi
echo "$RECENT_LOGS" | grep -q "Arbitex API started"

echo ""
echo "All Feature 02 verify steps passed."
