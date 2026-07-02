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

if ! curl -sf localhost:8000/health >/dev/null 2>&1; then
  echo "Backend did not become healthy"
  docker compose logs backend 2>&1 | tail -40
  exit 1
fi

echo "==> Waiting for frontend..."
for _ in $(seq 1 60); do
  if curl -sf localhost:5173 >/dev/null 2>&1; then
    break
  fi
  sleep 1
done

if ! curl -sf localhost:5173 >/dev/null 2>&1; then
  echo "Frontend did not become reachable"
  docker compose logs frontend 2>&1 | tail -40
  exit 1
fi

echo "==> Clearing verify data"
docker compose exec -T postgres psql -U predge -c \
  "TRUNCATE learned_patterns, signal_outcomes, signals, market_latest_prices, price_snapshots, markets, ingestion_runs RESTART IDENTITY CASCADE;"

echo "==> Seeding verify data"
docker compose exec -T postgres psql -U predge -c "
INSERT INTO markets (id, exchange, external_id, slug, question, category, is_active, created_at, updated_at)
VALUES
  ('22222222-2222-2222-2222-222222222201', 'polymarket', 'verify-f18-a', 'verify-f18-a', 'Will CPI exceed 4 percent?', 'economics', true, now(), now()),
  ('22222222-2222-2222-2222-222222222202', 'kalshi', 'verify-f18-b', 'verify-f18-b', 'CPI above 4 percent?', 'economics', true, now(), now()),
  ('22222222-2222-2222-2222-222222222203', 'polymarket', 'verify-f18-c', 'verify-f18-c', 'Will inflation exceed 5 percent?', 'economics', true, now(), now());

INSERT INTO market_latest_prices (market_id, yes_price, no_price, volume_24h, liquidity, captured_at)
VALUES
  ('22222222-2222-2222-2222-222222222201', 0.6000, 0.4000, 1500.00, 0, now()),
  ('22222222-2222-2222-2222-222222222202', 0.4500, 0.5500, 900.00, 0, now()),
  ('22222222-2222-2222-2222-222222222203', 0.5500, 0.5000, 700.00, 0, now());

INSERT INTO signals (
  id, type, market_a_id, market_b_id, yes_price_a, yes_price_b,
  gap_pct, implied_profit_pct, analysis_status, detected_at
) VALUES (
  '44444444-4444-4444-4444-444444444401',
  'arb',
  '22222222-2222-2222-2222-222222222201',
  '22222222-2222-2222-2222-222222222202',
  0.6000, 0.4500, 0.1500, 0.1200, 'pending', now()
), (
  '44444444-4444-4444-4444-444444444402',
  'arb',
  '22222222-2222-2222-2222-222222222201',
  '22222222-2222-2222-2222-222222222203',
  0.6000, 0.5500, 0.0500, 0.0400, 'pending', now()
), (
  '44444444-4444-4444-4444-444444444403',
  'overround',
  '22222222-2222-2222-2222-222222222203',
  NULL,
  0.5500, NULL, 0.0500, NULL, 'pending', now() - interval '2 days'
);

INSERT INTO ingestion_runs (
  id, run_type, status, markets_fetched, signals_found, started_at, completed_at
) VALUES (
  '66666666-6666-6666-6666-666666666601',
  'markets',
  'completed',
  3,
  2,
  now() - interval '5 minutes',
  now() - interval '4 minutes'
);
"

echo "==> [1/6] Frontend serves HTML"
curl -sf localhost:5173 | grep -q 'id="root"'

echo "==> [2/6] GET /markets total"
curl -sf localhost:8000/markets?page=1\&page_size=1 | jq -e '.total == 3' >/dev/null

echo "==> [3/6] GET /signals/history today count"
curl -sf "localhost:8000/signals/history?from_date=${TODAY}&to_date=${TODAY}" \
  | jq -e '.total == 2' >/dev/null

echo "==> [4/6] GET /signals/history arb today (avg gap source)"
ARB_JSON="$(curl -sf "localhost:8000/signals/history?type=arb&from_date=${TODAY}&to_date=${TODAY}")"
echo "$ARB_JSON" | jq -e '.total == 2' >/dev/null
AVG="$(echo "$ARB_JSON" | jq '[.signals[].gap_pct | tonumber] | add / length')"
echo "$AVG" | jq -e '. == 0.1' >/dev/null

echo "==> [5/6] GET /insights/system markets run"
curl -sf localhost:8000/insights/system \
  | jq -e '.[] | select(.run_type == "markets") | .runs[0].status == "completed"' >/dev/null

echo "==> [6/6] Frontend source files present"
test -f frontend/src/components/layout/Navbar.tsx
test -f frontend/src/components/dashboard/StatsBar.tsx
test -f frontend/src/pages/Dashboard.tsx

echo ""
echo "All Feature 18 verify steps passed."
echo "Manual: open http://localhost:5173 — confirm navbar links, stats numbers, live indicator ticking."
