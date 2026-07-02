#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

echo "==> Building and starting services..."
docker compose up --build -d

echo "==> Waiting for backend..."
for _ in $(seq 1 30); do
  if curl -sf localhost:8000/health >/dev/null 2>&1; then
    break
  fi
  sleep 1
done

echo "==> [1/5] docker compose ps"
docker compose ps

echo "==> [2/5] GET /health"
curl -sf localhost:8000/health
echo ""

echo "==> [3/5] Postgres extensions"
docker compose exec -T postgres psql -U predge -c "\dx" | grep -E "vector|uuid-ossp"

echo "==> [4/5] Frontend HTML"
curl -sf localhost:5173 | head -1

echo "==> [5/5] Backend startup log"
docker compose logs backend 2>&1 | grep -q "Arbitex API started"

echo ""
echo "All Feature 01 verify steps passed."
