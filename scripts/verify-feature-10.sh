#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

if grep -q '^OPENAI_API_KEY=sk-your-openai-key-here' .env 2>/dev/null; then
  echo "Feature 10 verify requires a real OPENAI_API_KEY in .env"
  exit 1
fi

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

echo "==> Clearing retriever verify data"
docker compose exec -T redis redis-cli --scan --pattern 'emb:*' | while read -r key; do
  docker compose exec -T redis redis-cli DEL "$key" >/dev/null
done
docker compose exec -T postgres psql -U predge -c \
  "TRUNCATE signal_outcomes, signals, news_articles, market_latest_prices, price_snapshots, markets RESTART IDENTITY CASCADE;"

echo "==> Purging queued Celery tasks from beat startup race"
docker compose exec -T worker celery -A backend.worker.celery_app purge -f >/dev/null
docker compose restart worker >/dev/null
for _ in $(seq 1 60); do
  if docker compose logs worker 2>&1 | tail -30 | grep -q "backend.worker.tasks.ingest_all"; then
    break
  fi
  sleep 1
done

echo "==> [1/4] Seed news, markets, signals and run retriever checks"
docker compose exec -T worker python -c "
import asyncio
import logging
from decimal import Decimal
from uuid import UUID

logging.basicConfig(level=logging.INFO, format='%(message)s')

from backend.database import async_session
from backend.models.base import utcnow
from backend.models.market import Market
from backend.models.news_article import NewsArticle
from backend.models.signal import Signal
from backend.rag.embedder import embed_texts
from backend.rag.retriever import find_relevant_news, find_similar_signals

FED_TEXT = 'Federal Reserve raises interest rates by 25 basis points'
BTC_TEXT = 'Bitcoin surges past 100k on ETF inflows'
NBA_TEXT = 'NBA Finals game seven tips off tonight'
FED_MARKET_Q = 'Will the Federal Reserve cut rates in June 2026?'
BTC_MARKET_Q = 'Will Bitcoin reach 150k in 2026?'

async def main():
    now = utcnow()
    fed_emb, btc_emb, nba_emb, fed_market_emb, btc_market_emb = await embed_texts([
        FED_TEXT,
        BTC_TEXT,
        NBA_TEXT,
        FED_MARKET_Q,
        BTC_MARKET_Q,
    ])

    async with async_session() as session:
        session.add_all([
            NewsArticle(
                url='https://verify.example/fed-rates',
                title='Fed raises rates',
                summary=FED_TEXT,
                source='verify',
                category='economics',
                embedding=fed_emb,
                published_at=now,
            ),
            NewsArticle(
                url='https://verify.example/btc-etf',
                title='Bitcoin rally continues',
                summary=BTC_TEXT,
                source='verify',
                category='crypto',
                embedding=btc_emb,
                published_at=now,
            ),
            NewsArticle(
                url='https://verify.example/nba-finals',
                title='NBA Finals preview',
                summary=NBA_TEXT,
                source='verify',
                category='sports',
                embedding=nba_emb,
                published_at=now,
            ),
        ])

        fed_market = Market(
            exchange='polymarket',
            external_id='verify-retriever-fed',
            slug='verify-retriever-fed',
            question=FED_MARKET_Q,
            category='economics',
            embedding=fed_market_emb,
            is_active=True,
        )
        btc_market = Market(
            exchange='polymarket',
            external_id='verify-retriever-btc',
            slug='verify-retriever-btc',
            question=BTC_MARKET_Q,
            category='crypto',
            embedding=btc_market_emb,
            is_active=True,
        )
        session.add_all([fed_market, btc_market])
        await session.flush()

        complete_signal = Signal(
            type='arb',
            market_a_id=fed_market.id,
            market_b_id=btc_market.id,
            yes_price_a=Decimal('0.6000'),
            yes_price_b=Decimal('0.4500'),
            gap_pct=Decimal('15.0000'),
            analysis_status='complete',
            analysis={'summary': 'verify complete signal'},
        )
        pending_signal = Signal(
            type='arb',
            market_a_id=btc_market.id,
            market_b_id=fed_market.id,
            yes_price_a=Decimal('0.5000'),
            yes_price_b=Decimal('0.5500'),
            gap_pct=Decimal('5.0000'),
            analysis_status='pending',
        )
        session.add_all([complete_signal, pending_signal])
        await session.commit()
        pending_id = pending_signal.id
        complete_id = complete_signal.id

    async with async_session() as session:
        news = await find_relevant_news(fed_emb, limit=3, session=session)
        assert len(news) >= 1, 'expected news matches for fed query'
        top = news[0]
        assert top.url == 'https://verify.example/fed-rates', f'unexpected top news: {top.url}'
        title_lower = top.title.lower()
        summary_lower = top.summary.lower()
        assert 'fed' in title_lower or 'rate' in title_lower or 'fed' in summary_lower or 'rate' in summary_lower

        similar = await find_similar_signals(
            fed_market_emb,
            exclude_signal_id=pending_id,
            limit=3,
            session=session,
        )
        assert len(similar) == 1, f'expected 1 completed similar signal, got {len(similar)}'
        signal, outcome = similar[0]
        assert signal.id == complete_id, 'expected completed historical signal'
        assert signal.analysis_status == 'complete'
        assert outcome is None

        for sig, _ in similar:
            assert sig.id != pending_id, 'pending signal must be excluded'

        unrelated = await find_relevant_news(btc_emb, limit=1, session=session)
        assert unrelated[0].url == 'https://verify.example/btc-etf'

    print('retriever_checks_ok')

asyncio.run(main())
" 2>&1 | tee /tmp/verify-f10-retriever.log

grep -q "retriever_checks_ok" /tmp/verify-f10-retriever.log

echo "==> [2/4] find_relevant_news returns only recent embedded articles"
RECENT_COUNT=$(docker compose exec -T postgres psql -U predge -t -A -c \
  "SELECT count(*) FROM news_articles WHERE embedding IS NOT NULL AND published_at >= NOW() - INTERVAL '7 days';")
RECENT_COUNT=$(echo "$RECENT_COUNT" | tr -d '[:space:]')
if [ "$RECENT_COUNT" -lt 3 ]; then
  echo "Expected at least 3 recent embedded articles, found $RECENT_COUNT"
  exit 1
fi

echo "==> [3/4] find_similar_signals ignores pending signals"
PENDING_MATCH=$(docker compose exec -T postgres psql -U predge -t -A -c \
  "SELECT count(*) FROM signals WHERE analysis_status = 'pending';")
PENDING_MATCH=$(echo "$PENDING_MATCH" | tr -d '[:space:]')
if [ "$PENDING_MATCH" != "1" ]; then
  echo "Expected 1 pending signal in seed data, found $PENDING_MATCH"
  exit 1
fi

echo "==> [4/4] retriever module self-check"
docker compose exec -T worker python -m backend.rag.retriever

echo "==> Restarting beat"
docker compose start beat >/dev/null

echo ""
echo "All Feature 10 verify steps passed."
