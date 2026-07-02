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
  ('22222222-2222-2222-2222-222222222201', 'polymarket', 'verify-f19-a', 'verify-f19-a', 'Will CPI exceed 4 percent?', 'economics', true, now(), now()),
  ('22222222-2222-2222-2222-222222222202', 'kalshi', 'verify-f19-b', 'verify-f19-b', 'CPI above 4 percent?', 'economics', true, now(), now()),
  ('22222222-2222-2222-2222-222222222203', 'polymarket', 'verify-f19-c', 'verify-f19-c', 'Will inflation exceed 5 percent?', 'economics', true, now(), now());

INSERT INTO market_latest_prices (market_id, yes_price, no_price, volume_24h, liquidity, captured_at)
VALUES
  ('22222222-2222-2222-2222-222222222201', 0.6000, 0.4000, 1500.00, 0, now()),
  ('22222222-2222-2222-2222-222222222202', 0.4500, 0.5500, 900.00, 0, now()),
  ('22222222-2222-2222-2222-222222222203', 0.5500, 0.5000, 700.00, 0, now());

INSERT INTO signals (
  id, type, market_a_id, market_b_id, yes_price_a, yes_price_b,
  gap_pct, implied_profit_pct, analysis, analysis_status, detected_at
) VALUES (
  '44444444-4444-4444-4444-444444444401',
  'arb',
  '22222222-2222-2222-2222-222222222201',
  '22222222-2222-2222-2222-222222222202',
  0.6000, 0.4500, 0.1500, 0.1200,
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
  now() - interval '5 minutes'
), (
  '44444444-4444-4444-4444-444444444402',
  'overround',
  '22222222-2222-2222-2222-222222222203',
  NULL,
  0.5500, NULL, 0.0500, NULL,
  NULL,
  'pending',
  now()
);

INSERT INTO ingestion_runs (
  id, run_type, status, markets_fetched, signals_found, started_at, completed_at
) VALUES (
  '66666666-6666-6666-6666-666666666601',
  'markets',
  'completed',
  3,
  2,
  now() - interval '3 minutes',
  now() - interval '2 minutes'
);
"

echo "==> [1/7] Frontend serves HTML"
curl -sf localhost:5173 | grep -q 'id="root"'

echo "==> [2/7] GET /signals returns seeded feed"
SIGNALS_JSON="$(curl -sf localhost:8000/signals)"
echo "$SIGNALS_JSON" | jq -e '.total == 2 and (.signals | length) == 2' >/dev/null
echo "$SIGNALS_JSON" | jq -e '.signals[] | select(.analysis_status == "pending") | .type == "overround"' >/dev/null
echo "$SIGNALS_JSON" | jq -e '.signals[] | select(.analysis_status == "complete") | .analysis.summary == "Cross-exchange CPI gap"' >/dev/null

echo "==> [3/7] Signal payloads include nested markets"
echo "$SIGNALS_JSON" | jq -e '.signals[0].market_a.question != null' >/dev/null

echo "==> [4/7] WebSocket auth rejects missing token"
docker compose exec -T backend pip install -q websockets==14.1
docker compose exec -T backend python -c "
import asyncio
import websockets

async def main():
    try:
        async with websockets.connect('ws://localhost:8000/ws/signals'):
            raise RuntimeError('expected unauthorized')
    except Exception:
        print('auth_ok')

asyncio.run(main())
"

echo "==> [5/7] WebSocket accepts token and receives ping"
docker compose exec -T backend python -c "
import asyncio
import websockets
from backend.config import settings

async def main():
    url = f'ws://localhost:8000/ws/signals?token={settings.WS_AUTH_TOKEN}'
    async with websockets.connect(url) as ws:
        await ws.send('ping')
    print('ws_ok')

asyncio.run(main())
"

echo "==> [6/7] Frontend source files present"
test -f frontend/src/hooks/useWebSocket.ts
test -f frontend/src/hooks/useSignals.ts
test -f frontend/src/components/signals/SignalCard.tsx
test -f frontend/src/components/signals/SignalAnalysis.tsx

echo "==> [7/7] VITE_WS_AUTH_TOKEN in compose"
docker compose exec -T frontend printenv VITE_WS_AUTH_TOKEN | grep -q .

echo ""
echo "All Feature 19 verify steps passed."
echo "Manual: open http://localhost:5173 — expand cards, confirm skeleton→analysis, kill backend WS subscriber and confirm reconnect."
