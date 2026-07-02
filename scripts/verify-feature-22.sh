#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

TODAY="$(date -u +%Y-%m-%d)"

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
INSERT INTO markets (id, exchange, external_id, slug, question, category, is_active, created_at, updated_at)
VALUES
  ('22222222-2222-2222-2222-222222222201', 'polymarket', 'verify-f22-a', 'verify-f22-a', 'Will CPI exceed 4 percent?', 'economics', true, now(), now()),
  ('22222222-2222-2222-2222-222222222202', 'kalshi', 'verify-f22-b', 'verify-f22-b', 'CPI above 4 percent?', 'economics', true, now(), now()),
  ('22222222-2222-2222-2222-222222222203', 'polymarket', 'verify-f22-c', 'verify-f22-c', 'Will inflation exceed 5 percent?', 'economics', true, now(), now());

INSERT INTO market_latest_prices (market_id, yes_price, no_price, volume_24h, liquidity, captured_at)
VALUES
  ('22222222-2222-2222-2222-222222222201', 0.6000, 0.4000, 1500.00, 0, now()),
  ('22222222-2222-2222-2222-222222222202', 0.4500, 0.5500, 900.00, 0, now()),
  ('22222222-2222-2222-2222-222222222203', 0.5500, 0.5000, 700.00, 0, now());

INSERT INTO signals (
  id, type, market_a_id, market_b_id, yes_price_a, yes_price_b,
  gap_pct, implied_profit_pct, overpriced_side, analysis, analysis_status,
  outcome_status, detected_at
) VALUES (
  '44444444-4444-4444-4444-444444444401',
  'arb',
  '22222222-2222-2222-2222-222222222201',
  '22222222-2222-2222-2222-222222222202',
  0.6000, 0.4500, 0.1500, 0.1200, NULL,
  '{
    \"summary\": \"Cross-exchange CPI gap\",
    \"durability\": \"durable\",
    \"durability_reason\": \"Thin Kalshi book\",
    \"cause\": \"liquidity_imbalance\",
    \"cause_confidence\": 0.82,
    \"news_context\": [],
    \"historical_precedent\": \"Similar CPI gaps persisted\",
    \"confidence\": 7
  }'::jsonb,
  'complete',
  'persisted',
  '${TODAY}'::timestamptz
), (
  '44444444-4444-4444-4444-444444444402',
  'overround',
  '22222222-2222-2222-2222-222222222203',
  NULL,
  0.5500, NULL, 0.0500, NULL, 'yes',
  NULL,
  'pending',
  NULL,
  '${TODAY}'::timestamptz
), (
  '44444444-4444-4444-4444-444444444403',
  'arb',
  '22222222-2222-2222-2222-222222222201',
  '22222222-2222-2222-2222-222222222202',
  0.6000, 0.5000, 0.1000, 0.0800, NULL,
  NULL,
  'complete',
  'closed',
  '${TODAY}'::timestamptz - interval '3 days'
);
"

echo "==> [1/7] GET /signals/history — all signals"
curl -sf localhost:8000/signals/history \
  | jq -e '.total == 3 and (.signals | length) == 3' >/dev/null

echo "==> [2/7] GET /signals/history?type=arb"
curl -sf 'localhost:8000/signals/history?type=arb' \
  | jq -e '.total == 2' >/dev/null

echo "==> [3/7] GET /signals/history?outcome_status=persisted"
curl -sf 'localhost:8000/signals/history?outcome_status=persisted' \
  | jq -e '.total == 1 and .signals[0].outcome_status == "persisted"' >/dev/null

echo "==> [4/7] GET /signals/history?outcome_status=unresolved"
curl -sf 'localhost:8000/signals/history?outcome_status=unresolved' \
  | jq -e '.total == 1 and .signals[0].type == "overround"' >/dev/null

echo "==> [5/7] GET /signals/history date filter"
curl -sf "localhost:8000/signals/history?from_date=${TODAY}&to_date=${TODAY}" \
  | jq -e '.total == 2' >/dev/null

echo "==> [6/7] Frontend source file"
test -f frontend/src/pages/History.tsx
grep -q 'getSignalHistory' frontend/src/pages/History.tsx
grep -q 'OutcomeTag' frontend/src/pages/History.tsx

echo "==> [7/7] Frontend serves HTML"
curl -sf localhost:5173 | grep -q 'id="root"'

echo "==> Restarting worker + beat"
docker compose start worker beat >/dev/null

echo ""
echo "All Feature 22 verify steps passed."
echo "Manual: open http://localhost:5173/history — filter, expand row, confirm OutcomeTag."
