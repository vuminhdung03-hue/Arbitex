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

if ! curl -sf localhost:8000/health >/dev/null 2>&1; then
  echo "Backend did not become healthy"
  exit 1
fi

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
INSERT INTO markets (id, exchange, external_id, slug, question, category, is_active, resolved_outcome, created_at, updated_at)
VALUES
  ('22222222-2222-2222-2222-222222222201', 'polymarket', 'verify-f20-poly', 'verify-f20-poly', 'Will CPI exceed 4 percent in 2026?', 'economics', true, NULL, now(), now()),
  ('22222222-2222-2222-2222-222222222202', 'kalshi', 'verify-f20-kalshi', 'verify-f20-kalshi', 'CPI above 4 percent in 2026?', 'economics', true, NULL, now(), now()),
  ('22222222-2222-2222-2222-222222222203', 'polymarket', 'verify-f20-resolved', 'verify-f20-resolved', 'Will inflation exceed 5 percent?', 'politics', false, 'yes', now(), now());

INSERT INTO market_latest_prices (market_id, yes_price, no_price, volume_24h, liquidity, captured_at)
VALUES
  ('22222222-2222-2222-2222-222222222201', 0.6000, 0.4000, 1500000.00, 0, now()),
  ('22222222-2222-2222-2222-222222222202', 0.4500, 0.5500, 900000.00, 0, now()),
  ('22222222-2222-2222-2222-222222222203', 1.0000, 0.0000, 500.00, 0, now());

INSERT INTO price_snapshots (id, market_id, yes_price, no_price, volume_24h, liquidity, captured_at)
VALUES
  ('33333333-3333-3333-3333-333333333301', '22222222-2222-2222-2222-222222222201', 0.5800, 0.4200, 1200000.00, 0, now() - interval '4 hours'),
  ('33333333-3333-3333-3333-333333333302', '22222222-2222-2222-2222-222222222201', 0.5900, 0.4100, 1300000.00, 0, now() - interval '2 hours'),
  ('33333333-3333-3333-3333-333333333303', '22222222-2222-2222-2222-222222222201', 0.6000, 0.4000, 1500000.00, 0, now());
"

echo "==> [1/7] GET /markets"
MARKETS_JSON="$(curl -sf localhost:8000/markets)"
echo "$MARKETS_JSON" | jq -e '.total == 3 and (.markets | length) == 3' >/dev/null

echo "==> [2/7] GET /markets?exchange=polymarket"
curl -sf 'localhost:8000/markets?exchange=polymarket' \
  | jq -e '.total == 2 and (.markets | all(.exchange == "polymarket"))' >/dev/null

echo "==> [3/7] GET /markets?category=economics"
curl -sf 'localhost:8000/markets?category=economics' \
  | jq -e '.total == 2 and (.markets | all(.category == "economics"))' >/dev/null

echo "==> [4/7] GET /markets/{id} with price history"
DETAIL_JSON="$(curl -sf localhost:8000/markets/22222222-2222-2222-2222-222222222201)"
echo "$DETAIL_JSON" | jq -e '.price_history | length >= 3' >/dev/null
echo "$DETAIL_JSON" | jq -e '.question != null and .yes_price != null' >/dev/null

echo "==> [5/7] Resolved market has outcome"
curl -sf localhost:8000/markets/22222222-2222-2222-2222-222222222203 \
  | jq -e '.resolved_outcome == "yes"' >/dev/null

echo "==> [6/7] Frontend source files present"
test -f frontend/src/pages/Markets.tsx
test -f frontend/src/pages/MarketDetail.tsx
test -f frontend/src/components/markets/MarketRow.tsx
test -f frontend/src/components/charts/PriceChart.tsx

echo "==> [7/7] Frontend serves HTML"
curl -sf localhost:5173 | grep -q 'id="root"'

echo ""
echo "All Feature 20 verify steps passed."
echo "Manual: open http://localhost:5173/markets — filter, search, click row, confirm price chart."
