#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

echo "==> Building and starting services..."
docker compose up --build -d
docker compose stop beat worker >/dev/null 2>&1 || true

echo "==> Waiting for backend..."
for _ in $(seq 1 60); do
  if curl -sf localhost:8000/health >/dev/null 2>&1; then
    break
  fi
  sleep 1
done

echo "==> Waiting for frontend..."
for _ in $(seq 1 60); do
  if curl -sf localhost:5173 >/dev/null 2>&1; then
    break
  fi
  sleep 1
done

echo "==> Clearing verify data"
docker compose exec -T postgres psql -U predge -c \
  "TRUNCATE learned_patterns, signal_outcomes, signals, market_latest_prices, price_snapshots, markets, ingestion_runs RESTART IDENTITY CASCADE;"

echo "==> Seeding verify data"
docker compose exec -T postgres psql -U predge -c "
INSERT INTO learned_patterns (
  id, pattern_type, category, cause, sample_size, metric_value, metadata, computed_at
) VALUES (
  '55555555-5555-5555-5555-555555555501',
  'cause_accuracy',
  'economics',
  'liquidity_imbalance',
  10,
  0.8000,
  '{}'::jsonb,
  now()
), (
  '55555555-5555-5555-5555-555555555502',
  'cause_accuracy',
  'politics',
  'liquidity_imbalance',
  5,
  0.6000,
  '{}'::jsonb,
  now()
), (
  '55555555-5555-5555-5555-555555555503',
  'category_durability',
  'economics',
  NULL,
  20,
  0.7500,
  '{}'::jsonb,
  now()
);

INSERT INTO ingestion_runs (
  id, run_type, status, markets_fetched, signals_found, articles_fetched, outcomes_tracked,
  started_at, completed_at
) VALUES (
  '66666666-6666-6666-6666-666666666601',
  'markets',
  'completed',
  120,
  2,
  NULL,
  NULL,
  now() - interval '10 minutes',
  now() - interval '9 minutes'
), (
  '66666666-6666-6666-6666-666666666602',
  'news',
  'completed',
  NULL,
  NULL,
  42,
  NULL,
  now() - interval '20 minutes',
  now() - interval '19 minutes'
), (
  '66666666-6666-6666-6666-666666666603',
  'outcomes',
  'completed',
  NULL,
  NULL,
  NULL,
  8,
  now() - interval '1 hour',
  now() - interval '59 minutes'
), (
  '66666666-6666-6666-6666-666666666604',
  'resolutions',
  'completed',
  NULL,
  NULL,
  NULL,
  NULL,
  now() - interval '2 hours',
  now() - interval '1 hour 58 minutes'
), (
  '66666666-6666-6666-6666-666666666605',
  'patterns',
  'failed',
  NULL,
  NULL,
  NULL,
  NULL,
  now() - interval '3 hours',
  now() - interval '2 hours 59 minutes'
);
"

echo "==> [1/6] GET /insights/patterns"
curl -sf localhost:8000/insights/patterns \
  | jq -e 'length >= 2' >/dev/null

echo "==> [2/6] GET /insights/calibration"
curl -sf localhost:8000/insights/calibration \
  | jq -e '.scores[] | select(.cause == "liquidity_imbalance") | .sample_size == 15' >/dev/null

echo "==> [3/6] GET /insights/system — 5 run types"
curl -sf localhost:8000/insights/system \
  | jq -e 'map(.run_type) | index("markets") != null and index("patterns") != null' >/dev/null
curl -sf localhost:8000/insights/system \
  | jq -e 'length == 5' >/dev/null

echo "==> [4/6] Failed patterns run present"
curl -sf localhost:8000/insights/system \
  | jq -e '.[] | select(.run_type == "patterns") | .runs[0].status == "failed"' >/dev/null

echo "==> [5/6] Frontend source files"
test -f frontend/src/pages/Insights.tsx
test -f frontend/src/components/insights/InsightPatternRow.tsx
test -f frontend/src/components/charts/CalibrationChart.tsx
test -f frontend/src/components/common/RunStatusDot.tsx

echo "==> [6/6] Frontend serves HTML"
curl -sf localhost:5173 | grep -q 'id="root"'

echo ""
echo "All Feature 21 verify steps passed."
echo "Manual: open http://localhost:5173/insights — confirm 3 sections, empty states, chart with n>=5 causes."
