#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

echo "==> Building and starting services..."
docker compose up --build -d

echo "==> Waiting for worker to register tasks..."
for _ in $(seq 1 60); do
  if docker compose logs worker 2>&1 | tail -30 | grep -q "backend.worker.tasks.ingest_all"; then
    break
  fi
  sleep 1
done

echo "==> Stopping beat so scheduled ingest does not overlap verify"
docker compose stop beat >/dev/null

echo "==> Clearing stuck markets ingestion runs from prior sessions"
docker compose exec -T postgres psql -U predge -c \
  "UPDATE ingestion_runs SET status='failed', error='verify cleanup', completed_at=now()
   WHERE run_type='markets' AND status='running';"

echo "==> [1/4] Worker registers all 5 tasks"
docker compose logs worker 2>&1 | tail -40 | grep -q "backend.worker.tasks.ingest_all"
docker compose logs worker 2>&1 | tail -40 | grep -q "backend.worker.tasks.ingest_news"
docker compose logs worker 2>&1 | tail -40 | grep -q "backend.worker.tasks.track_outcomes"
docker compose logs worker 2>&1 | tail -40 | grep -q "backend.worker.tasks.fetch_resolutions"
docker compose logs worker 2>&1 | tail -40 | grep -q "backend.worker.tasks.extract_patterns"

echo "==> [2/4] Worker executes ingest_all via Celery"
docker compose exec -T worker celery -A backend.worker.celery_app call backend.worker.tasks.ingest_all >/dev/null
for _ in $(seq 1 30); do
  if docker compose logs worker 2>&1 | grep -qE "\[tasks/ingest_all\] (started|skipped)|Task backend\.worker\.tasks\.ingest_all.*received"; then
    break
  fi
  sleep 1
done
if ! docker compose logs worker 2>&1 | grep -qE "\[tasks/ingest_all\] (started|skipped)|Task backend\.worker\.tasks\.ingest_all.*received"; then
  echo "Expected ingest_all Celery execution log in worker output"
  docker compose logs worker 2>&1 | tail -40
  exit 1
fi

INGEST_INTERVAL=$(docker compose exec -T worker python - <<'PY'
from backend.config import settings

print(settings.INGESTION_INTERVAL_SECS)
PY
)
INGEST_INTERVAL=$(echo "$INGEST_INTERVAL" | tr -d '[:space:]')
WAIT_SECS=$((INGEST_INTERVAL * 2 + 30))

echo "==> [3/4] Beat sends ingest-markets every ~${INGEST_INTERVAL}s (wait for 2 fires, up to ${WAIT_SECS}s)"
docker compose start beat >/dev/null
BEAT_SENDS=0
for _ in $(seq 1 "$WAIT_SECS"); do
  BEAT_SENDS=$(docker compose logs beat 2>&1 | grep -c "Scheduler: Sending due task ingest-markets" || true)
  if [ "$BEAT_SENDS" -ge 2 ]; then
    break
  fi
  sleep 1
done
if [ "$BEAT_SENDS" -lt 2 ]; then
  echo "Expected at least 2 ingest-markets beat sends (~${INGEST_INTERVAL}s interval), found $BEAT_SENDS"
  docker compose logs beat 2>&1 | tail -20
  exit 1
fi

echo "==> [4/4] Redis has Celery result keys"
CELERY_RESULT_KEYS=$(docker compose exec -T redis redis-cli --scan --pattern "celery-task-meta-*" | wc -l | tr -d ' ')
if [ "$CELERY_RESULT_KEYS" -lt 1 ]; then
  echo "Expected celery-task-meta-* keys in Redis, found $CELERY_RESULT_KEYS"
  docker compose exec -T redis redis-cli --scan --pattern "*"
  exit 1
fi

echo ""
echo "All Feature 03 verify steps passed."
