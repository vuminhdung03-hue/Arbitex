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
  docker compose logs backend 2>&1 | tail -40
  exit 1
fi

echo "==> Clearing verify data"
docker compose exec -T postgres psql -U predge -c \
  "TRUNCATE learned_patterns, signal_outcomes, signals, market_latest_prices, price_snapshots, markets, ingestion_runs RESTART IDENTITY CASCADE;"

echo "==> [1/8] GET /insights/patterns (empty)"
PATTERNS_EMPTY="$(curl -sf localhost:8000/insights/patterns)"
if [ "$PATTERNS_EMPTY" != "[]" ]; then
  echo "Expected empty patterns list, got: $PATTERNS_EMPTY"
  exit 1
fi

echo "==> Seeding verify data"
docker compose exec -T postgres psql -U predge -c "
INSERT INTO markets (id, exchange, external_id, slug, question, category, is_active, created_at, updated_at)
VALUES
  ('22222222-2222-2222-2222-222222222201', 'polymarket', 'verify-f16-poly-a', 'verify-f16-poly-a', 'Will CPI exceed 4 percent in 2026?', 'economics', true, now(), now()),
  ('22222222-2222-2222-2222-222222222202', 'kalshi', 'verify-f16-kalshi-a', 'verify-f16-kalshi-a', 'CPI above 4 percent in 2026?', 'economics', true, now(), now()),
  ('22222222-2222-2222-2222-222222222203', 'polymarket', 'verify-f16-over', 'verify-f16-over', 'Will inflation exceed 5 percent?', 'economics', true, now(), now());

INSERT INTO market_latest_prices (market_id, yes_price, no_price, volume_24h, liquidity, captured_at)
VALUES
  ('22222222-2222-2222-2222-222222222201', 0.6000, 0.4000, 1500.00, 0, now()),
  ('22222222-2222-2222-2222-222222222202', 0.4500, 0.5500, 900.00, 0, now()),
  ('22222222-2222-2222-2222-222222222203', 0.5500, 0.5000, 700.00, 0, now());

INSERT INTO price_snapshots (id, market_id, yes_price, no_price, volume_24h, liquidity, captured_at)
VALUES
  ('33333333-3333-3333-3333-333333333301', '22222222-2222-2222-2222-222222222201', 0.5800, 0.4200, 1200.00, 0, now() - interval '2 hours'),
  ('33333333-3333-3333-3333-333333333302', '22222222-2222-2222-2222-222222222201', 0.6000, 0.4000, 1500.00, 0, now());

INSERT INTO signals (
  id, type, market_a_id, market_b_id, yes_price_a, yes_price_b,
  gap_pct, implied_profit_pct, overpriced_side, analysis, analysis_status,
  outcome_status, detected_at
) VALUES (
  '44444444-4444-4444-4444-444444444401',
  'arb',
  '22222222-2222-2222-2222-222222222201',
  '22222222-2222-2222-2222-222222222202',
  0.6000,
  0.4500,
  0.1500,
  0.1200,
  NULL,
  '{
    \"summary\": \"Cross-exchange CPI gap\",
    \"durability\": \"durable\",
    \"durability_reason\": \"Thin Kalshi book\",
    \"cause\": \"liquidity_imbalance\",
    \"cause_confidence\": 0.82,
    \"news_context\": [{
      \"headline\": \"CPI preview\",
      \"source\": \"Reuters\",
      \"relevance\": \"Inflation expectations\",
      \"published_at\": \"2026-07-01T12:00:00Z\"
    }],
    \"historical_precedent\": \"Similar CPI gaps persisted\",
    \"confidence\": 7
  }'::jsonb,
  'complete',
  'persisted',
  now() - interval '2 days'
), (
  '44444444-4444-4444-4444-444444444402',
  'overround',
  '22222222-2222-2222-2222-222222222203',
  NULL,
  0.5500,
  NULL,
  0.0500,
  NULL,
  'yes',
  NULL,
  'pending',
  NULL,
  now()
);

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
  id, run_type, status, markets_fetched, signals_found, started_at, completed_at
) VALUES (
  '66666666-6666-6666-6666-666666666601',
  'markets',
  'completed',
  120,
  2,
  now() - interval '10 minutes',
  now() - interval '9 minutes'
), (
  '66666666-6666-6666-6666-666666666602',
  'news',
  'completed',
  NULL,
  NULL,
  now() - interval '20 minutes',
  now() - interval '19 minutes'
);
UPDATE ingestion_runs SET articles_fetched = 42 WHERE id = '66666666-6666-6666-6666-666666666602';
"

echo "==> [2/8] GET /markets"
MARKETS_JSON="$(curl -sf localhost:8000/markets)"
echo "$MARKETS_JSON" | jq -e '.total == 3 and (.markets | length) == 3' >/dev/null
echo "$MARKETS_JSON" | jq -e '.markets[0] | has("yes_price") and has("volume_24h")' >/dev/null

echo "==> [3/8] GET /markets/{id}"
curl -sf "localhost:8000/markets/22222222-2222-2222-2222-222222222201" \
  | jq -e '.price_history | length >= 2' >/dev/null

echo "==> [4/8] GET /signals"
SIGNALS_JSON="$(curl -sf localhost:8000/signals)"
echo "$SIGNALS_JSON" | jq -e '.total == 2 and (.signals | length) == 2' >/dev/null
echo "$SIGNALS_JSON" | jq -e '.signals[] | select(.type == "arb") | .analysis.summary == "Cross-exchange CPI gap"' >/dev/null
echo "$SIGNALS_JSON" | jq -e '.signals[] | select(.type == "arb") | .market_a.question != null and .market_b.question != null' >/dev/null

echo "==> [5/8] GET /signals?type=arb"
ARB_JSON="$(curl -sf 'localhost:8000/signals?type=arb')"
echo "$ARB_JSON" | jq -e '.total == 1 and .signals[0].type == "arb"' >/dev/null

echo "==> [6/8] GET /signals/history filters"
curl -sf 'localhost:8000/signals/history?outcome_status=persisted' \
  | jq -e '.total == 1' >/dev/null
curl -sf 'localhost:8000/signals/history?outcome_status=unresolved' \
  | jq -e '.total == 1 and .signals[0].type == "overround"' >/dev/null

echo "==> [7/8] GET /insights/patterns + /insights/calibration"
curl -sf localhost:8000/insights/patterns \
  | jq -e 'length >= 2' >/dev/null
curl -sf localhost:8000/insights/calibration \
  | jq -e '.scores[] | select(.cause == "liquidity_imbalance") | .sample_size == 15' >/dev/null

echo "==> [8/8] GET /insights/system"
curl -sf localhost:8000/insights/system \
  | jq -e 'map(.run_type) | index("markets") != null and index("patterns") != null' >/dev/null
curl -sf localhost:8000/insights/system \
  | jq -e '.[] | select(.run_type == "markets") | .runs[0].status == "completed"' >/dev/null

echo ""
echo "All Feature 16 verify steps passed."
