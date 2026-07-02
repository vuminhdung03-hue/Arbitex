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

echo "==> Purging queued Celery tasks from beat startup race"
docker compose exec -T worker celery -A backend.worker.celery_app purge -f >/dev/null
docker compose restart worker >/dev/null
for _ in $(seq 1 60); do
  if docker compose logs worker 2>&1 | tail -30 | grep -q "backend.worker.tasks.ingest_all"; then
    break
  fi
  sleep 1
done

echo "==> Resetting ingestion tables for a clean verify run"
docker compose exec -T postgres psql -U predge -c \
  "TRUNCATE price_snapshots, market_latest_prices, markets, ingestion_runs RESTART IDENTITY CASCADE;"
docker compose exec -T postgres psql -U predge -c \
  "UPDATE ingestion_runs SET status='failed', error='verify cleanup', completed_at=now()
   WHERE run_type='markets' AND status='running';"

echo "==> Beat stopped for entire verify (restarted at end)"

trigger_ingest() {
  docker compose exec -T worker celery -A backend.worker.celery_app call backend.worker.tasks.ingest_all
}

wait_for_completed_run() {
  local completed_before="${1:-0}"
  for _ in $(seq 1 900); do
    COMPLETED_COUNT=$(docker compose exec -T postgres psql -U predge -t -A -c \
      "SELECT count(*) FROM ingestion_runs WHERE run_type = 'markets' AND status = 'completed';")
    COMPLETED_COUNT=$(echo "$COMPLETED_COUNT" | tr -d '[:space:]')
    if [ "$COMPLETED_COUNT" -gt "$completed_before" ]; then
      return 0
    fi
    RUNNING_COUNT=$(docker compose exec -T postgres psql -U predge -t -A -c \
      "SELECT count(*) FROM ingestion_runs WHERE run_type = 'markets' AND status = 'running';")
    RUNNING_COUNT=$(echo "$RUNNING_COUNT" | tr -d '[:space:]')
    FAILED_COUNT=$(docker compose exec -T postgres psql -U predge -t -A -c \
      "SELECT count(*) FROM ingestion_runs WHERE run_type = 'markets' AND status = 'failed';")
    FAILED_COUNT=$(echo "$FAILED_COUNT" | tr -d '[:space:]')
    if [ "$RUNNING_COUNT" = "0" ] && [ "$FAILED_COUNT" -gt "$completed_before" ]; then
      echo "Ingestion run failed without completing"
      docker compose exec -T postgres psql -U predge -c \
        "SELECT status, markets_fetched, error FROM ingestion_runs ORDER BY started_at DESC LIMIT 3;"
      docker compose logs worker 2>&1 | tail -40
      exit 1
    fi
    sleep 2
  done
  echo "Timed out waiting for ingestion run to complete"
  docker compose logs worker 2>&1 | tail -40
  exit 1
}

echo "==> [1/6] Trigger ingest_all manually"
COMPLETED_RUNS=0
trigger_ingest
wait_for_completed_run "$COMPLETED_RUNS"
COMPLETED_RUNS=1

echo "==> [2/6] Both exchanges present in markets"
EXCHANGE_ROWS=$(docker compose exec -T postgres psql -U predge -t -A -c \
  "SELECT exchange, count(*) FROM markets GROUP BY exchange ORDER BY exchange;")
echo "$EXCHANGE_ROWS"
echo "$EXCHANGE_ROWS" | grep -q "kalshi|"
echo "$EXCHANGE_ROWS" | grep -q "polymarket|"

MARKET_COUNT=$(docker compose exec -T postgres psql -U predge -t -A -c "SELECT count(*) FROM markets;")
MARKET_COUNT=$(echo "$MARKET_COUNT" | tr -d '[:space:]')
if [ "$MARKET_COUNT" -lt 1 ]; then
  echo "Expected markets in database, found $MARKET_COUNT"
  exit 1
fi

echo "==> [3/6] One price snapshot per market"
SNAPSHOT_COUNT=$(docker compose exec -T postgres psql -U predge -t -A -c "SELECT count(*) FROM price_snapshots;")
SNAPSHOT_COUNT=$(echo "$SNAPSHOT_COUNT" | tr -d '[:space:]')
if [ "$SNAPSHOT_COUNT" != "$MARKET_COUNT" ]; then
  echo "Expected $MARKET_COUNT snapshots, found $SNAPSHOT_COUNT"
  exit 1
fi

echo "==> [4/6] Second ingest doubles price_snapshots"
docker compose exec -T postgres psql -U predge -c \
  "UPDATE ingestion_runs SET status='failed', error='verify cleanup', completed_at=now()
   WHERE run_type='markets' AND status='running';"
MARKET_COUNT_BEFORE=$(docker compose exec -T postgres psql -U predge -t -A -c "SELECT count(*) FROM markets;")
MARKET_COUNT_BEFORE=$(echo "$MARKET_COUNT_BEFORE" | tr -d '[:space:]')
trigger_ingest
wait_for_completed_run "$COMPLETED_RUNS"
COMPLETED_RUNS=2
RUN_COUNT=$(docker compose exec -T postgres psql -U predge -t -A -c \
  "SELECT count(*) FROM ingestion_runs WHERE run_type='markets' AND status='completed';")
RUN_COUNT=$(echo "$RUN_COUNT" | tr -d '[:space:]')
FAILED_COUNT=$(docker compose exec -T postgres psql -U predge -t -A -c \
  "SELECT count(*) FROM ingestion_runs WHERE run_type='markets' AND status='failed';")
FAILED_COUNT=$(echo "$FAILED_COUNT" | tr -d '[:space:]')
if [ "$RUN_COUNT" != "2" ] || [ "$FAILED_COUNT" != "0" ]; then
  echo "Expected exactly 2 completed and 0 failed ingestion runs, found completed=$RUN_COUNT failed=$FAILED_COUNT"
  docker compose exec -T postgres psql -U predge -c \
    "SELECT status, markets_fetched, started_at, error FROM ingestion_runs ORDER BY started_at;"
  exit 1
fi
SNAPSHOT_COUNT_AFTER=$(docker compose exec -T postgres psql -U predge -t -A -c "SELECT count(*) FROM price_snapshots;")
SNAPSHOT_COUNT_AFTER=$(echo "$SNAPSHOT_COUNT_AFTER" | tr -d '[:space:]')
EXPECTED=$((SNAPSHOT_COUNT + MARKET_COUNT_BEFORE))
SNAPSHOT_DELTA=$((SNAPSHOT_COUNT_AFTER - EXPECTED))
# Exchanges can list new markets between runs; allow modest drift, reject extra ingests.
if [ "$SNAPSHOT_DELTA" -lt 0 ]; then
  echo "Expected at least $EXPECTED snapshots after second run (was $SNAPSHOT_COUNT + $MARKET_COUNT_BEFORE), found $SNAPSHOT_COUNT_AFTER"
  exit 1
fi
if [ "$SNAPSHOT_DELTA" -gt 500 ]; then
  echo "Expected at most $((EXPECTED + 500)) snapshots (got $SNAPSHOT_COUNT_AFTER) — possible stray ingest"
  exit 1
fi

echo "==> [5/6] Latest ingestion_run is completed"
docker compose exec -T postgres psql -U predge -c \
  "SELECT run_type, status, markets_fetched, completed_at IS NOT NULL AS has_completed_at
   FROM ingestion_runs ORDER BY started_at DESC LIMIT 1;" | grep -q "completed"

echo "==> [6/6] Category distribution exists"
CATEGORY_ROWS=$(docker compose exec -T postgres psql -U predge -t -A -c \
  "SELECT count(DISTINCT category) FROM markets;")
CATEGORY_ROWS=$(echo "$CATEGORY_ROWS" | tr -d '[:space:]')
if [ "$CATEGORY_ROWS" -lt 1 ]; then
  echo "Expected at least one category, found $CATEGORY_ROWS"
  exit 1
fi
docker compose exec -T postgres psql -U predge -c \
  "SELECT category, count(*) FROM markets GROUP BY category ORDER BY count(*) DESC;"

echo "==> Restarting beat"
docker compose start beat >/dev/null

echo ""
echo "All Feature 04 verify steps passed."
