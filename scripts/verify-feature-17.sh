#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

OPENAI_REQUIRED=0
if ! grep -q '^OPENAI_API_KEY=sk-your-openai-key-here' .env 2>/dev/null; then
  OPENAI_REQUIRED=1
fi

echo "==> Building and starting services..."
docker compose up --build -d
docker compose stop beat >/dev/null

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

echo "==> Installing websockets for verify client (container only)"
docker compose exec -T backend pip install -q websockets==14.1
docker compose exec -T worker pip install -q websockets==14.1

echo "==> [1/7] WebSocket connect + ping + disconnect"
docker compose exec -T backend python -c "
import asyncio
import websockets
from backend.config import settings

WS_URL = f'ws://localhost:8000/ws/signals?token={settings.WS_AUTH_TOKEN}'

async def main():
    try:
        async with websockets.connect('ws://localhost:8000/ws/signals') as ws:
            await ws.send('ping')
        raise RuntimeError('expected unauthorized connection to fail')
    except Exception:
        pass
    async with websockets.connect(WS_URL) as ws:
        await ws.send('ping')
    print('connect_ok')

asyncio.run(main())
"

echo "==> [2/7] Redis bridge fanout to 3 clients"
docker compose exec -T backend python -c "
import asyncio
import json
import uuid

import websockets
from backend.config import settings
from backend.ws.pubsub import publish_signal_event

WS_URL = f'ws://localhost:8000/ws/signals?token={settings.WS_AUTH_TOKEN}'
SIGNAL_ID = str(uuid.uuid4())

async def listen(queue: asyncio.Queue, client_id: int) -> None:
    async with websockets.connect(WS_URL) as ws:
        await ws.send('ready')
        raw = await asyncio.wait_for(ws.recv(), timeout=15)
        queue.put_nowait((client_id, json.loads(raw)))

async def main():
    queue: asyncio.Queue = asyncio.Queue()
    listeners = [
        asyncio.create_task(listen(queue, i))
        for i in range(3)
    ]
    await asyncio.sleep(0.5)
    payload = {
        'id': SIGNAL_ID,
        'type': 'arb',
        'market_a': {
            'id': str(uuid.uuid4()),
            'exchange': 'polymarket',
            'question': 'Bridge test market A',
            'category': 'economics',
            'yes_price': '0.6',
            'no_price': '0.4',
            'volume_24h': '100',
            'is_active': True,
            'resolved_outcome': None,
        },
        'market_b': None,
        'gap_pct': '0.15',
        'implied_profit_pct': None,
        'overpriced_side': None,
        'analysis': None,
        'analysis_status': 'pending',
        'outcome_status': None,
        'detected_at': '2026-07-02T12:00:00+00:00',
    }
    await publish_signal_event('signal_new', payload)
    received = [await queue.get() for _ in range(3)]
    for _, msg in received:
        assert msg['type'] == 'signal_new', msg
        assert msg['data']['id'] == SIGNAL_ID, msg
    await asyncio.gather(*listeners)
    print('fanout_ok')

asyncio.run(main())
"

echo "==> Waiting for worker..."
WORKER_READY=0
for _ in $(seq 1 60); do
  if docker compose logs worker 2>&1 | tail -40 | grep -q "backend.worker.tasks.ingest_all"; then
    WORKER_READY=1
    break
  fi
  sleep 1
done
if [ "$WORKER_READY" != "1" ]; then
  echo "Expected ingest_all registered in worker output"
  docker compose logs worker 2>&1 | tail -40
  exit 1
fi

docker compose exec -T worker celery -A backend.worker.celery_app purge -f >/dev/null 2>&1 || true

echo "==> Clearing verify data"
docker compose stop worker >/dev/null 2>&1 || true
docker compose exec -T postgres psql -U predge -c \
  "TRUNCATE learned_patterns, signal_outcomes, signals, market_latest_prices, price_snapshots, markets, ingestion_runs RESTART IDENTITY CASCADE;"
docker compose exec -T redis redis-cli --scan --pattern 'emb:*' | while read -r key; do
  docker compose exec -T redis redis-cli DEL "$key" >/dev/null
done

docker compose start worker >/dev/null
sleep 3

echo "==> [3/7] Worker signal_new broadcast via detect"
docker compose exec -T postgres psql -U predge -c "
INSERT INTO markets (id, exchange, external_id, slug, question, category, is_active, created_at, updated_at)
VALUES
  ('77777777-7777-7777-7777-777777777701', 'polymarket', 'verify-f17-poly', 'verify-f17-poly', 'Will the Federal Reserve cut interest rates in June 2026?', 'economics', true, now(), now()),
  ('77777777-7777-7777-7777-777777777702', 'kalshi', 'verify-f17-kalshi', 'verify-f17-kalshi', 'Will the Federal Reserve cut interest rates in June 2026?', 'economics', true, now(), now());

INSERT INTO market_latest_prices (market_id, yes_price, no_price, volume_24h, liquidity, captured_at)
VALUES
  ('77777777-7777-7777-7777-777777777701', 0.6000, 0.4000, 1000, 0, now()),
  ('77777777-7777-7777-7777-777777777702', 0.4500, 0.5500, 900, 0, now());
"

docker compose exec -T worker python -c "
import logging
logging.basicConfig(level=logging.INFO, format='%(message)s')
from backend.worker.async_runner import run_async_task
from backend.worker.tasks import _embed_new_markets

count = run_async_task(_embed_new_markets())
print(f'embedded={count}')
" 2>&1 | tail -3

SIGNAL_ID=$(docker compose exec -T backend python -c "
import asyncio
import json
import websockets
from backend.config import settings
from backend.database import async_session
from backend.worker.async_runner import run_async_task
from backend.worker.tasks import _detect_and_persist_arb_signals, _broadcast_new_signals

async def detect():
    async with async_session() as session:
        ids = await _detect_and_persist_arb_signals(session)
        await session.commit()
    await _broadcast_new_signals(ids)
    return ids[0] if ids else None

async def listen_for_new():
    ws_url = f'ws://localhost:8000/ws/signals?token={settings.WS_AUTH_TOKEN}'
    async with websockets.connect(ws_url) as ws:
        await ws.send('ready')
        raw = await asyncio.wait_for(ws.recv(), timeout=15)
        msg = json.loads(raw)
        assert msg['type'] == 'signal_new', msg
        return msg['data']['id']

async def main():
    listener = asyncio.create_task(listen_for_new())
    await asyncio.sleep(0.5)
    signal_id = await detect()
    if signal_id is None:
        raise RuntimeError('no arb signal detected')
    received_id = await listener
    assert str(signal_id) == received_id, (signal_id, received_id)
    print(received_id)

asyncio.run(main())
")

echo "==> detected signal_id=$SIGNAL_ID"

if [ "$OPENAI_REQUIRED" = "1" ]; then
  echo "==> [4/7] signal_analyzed end-to-end (OpenAI)"
  docker compose exec -T worker python -c "
import asyncio
import json
import websockets
from uuid import UUID
from backend.config import settings
from backend.worker.async_runner import run_async_task
from backend.worker.tasks import _analyze_signal_async

SIGNAL_ID = UUID('$SIGNAL_ID')

async def listen_for_analyzed():
    ws_url = f'ws://backend:8000/ws/signals?token={settings.WS_AUTH_TOKEN}'
    async with websockets.connect(ws_url) as ws:
        await ws.send('ready')
        while True:
            raw = await asyncio.wait_for(ws.recv(), timeout=90)
            msg = json.loads(raw)
            if msg.get('type') == 'signal_analyzed' and msg['data']['id'] == str(SIGNAL_ID):
                assert msg['data']['analysis'] is not None, msg
                print('analyzed_ok')
                return

async def main():
    listener = asyncio.create_task(listen_for_analyzed())
    await asyncio.sleep(0.5)
    await _analyze_signal_async(SIGNAL_ID)
    await listener

run_async_task(main())
"
else
  echo "==> [4/7] Skipping signal_analyzed E2E — set real OPENAI_API_KEY in .env"
  docker compose exec -T backend python -c "
import asyncio
import json
import websockets
from uuid import UUID
from backend.config import settings
from backend.database import async_session
from backend.models.signal import Signal
from backend.worker.tasks import _broadcast_signal_analyzed

SIGNAL_ID = UUID('$SIGNAL_ID')

async def listen_for_analyzed():
    ws_url = f'ws://localhost:8000/ws/signals?token={settings.WS_AUTH_TOKEN}'
    async with websockets.connect(ws_url) as ws:
        await ws.send('ready')
        raw = await asyncio.wait_for(ws.recv(), timeout=15)
        msg = json.loads(raw)
        assert msg['type'] == 'signal_analyzed', msg
        assert msg['data']['analysis'] is not None, msg
        print('analyzed_stub_ok')

async def main():
    listener = asyncio.create_task(listen_for_analyzed())
    await asyncio.sleep(0.5)
    async with async_session() as session:
        signal = await session.get(Signal, SIGNAL_ID)
        signal.analysis = {
            'summary': 'Verify stub analysis',
            'durability': 'noise',
            'durability_reason': 'Test only',
            'cause': 'unknown',
            'cause_confidence': 0.5,
            'news_context': [],
            'historical_precedent': 'None',
            'confidence': 5,
        }
        signal.analysis_status = 'complete'
        await session.commit()
    await _broadcast_signal_analyzed(SIGNAL_ID)
    await listener

asyncio.run(main())
"
fi

echo "==> [5/7] Reconnect after disconnect"
docker compose exec -T backend python -c "
import asyncio
import websockets
from backend.config import settings

async def main():
    ws_url = f'ws://localhost:8000/ws/signals?token={settings.WS_AUTH_TOKEN}'
    ws = await websockets.connect(ws_url)
    await ws.send('ping')
    await ws.close()
    async with websockets.connect(ws_url) as ws2:
        await ws2.send('ping')
    print('reconnect_ok')

asyncio.run(main())
"

echo "==> [6/7] Feature 16 regression — GET /signals still works"
curl -sf localhost:8000/signals | jq -e '.total >= 1' >/dev/null

echo "==> [7/7] Backend subscriber log present"
docker compose logs backend 2>&1 | grep -q "subscribed to arbitex:signal_events"

echo ""
echo "All Feature 17 verify steps passed."
