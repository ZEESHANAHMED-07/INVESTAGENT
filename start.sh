#!/usr/bin/env bash
set -euo pipefail

mkdir -p "$(dirname "${RAG_DB_PATH:-/data/rag.sqlite}")"

if [ -n "${DATABASE_URL:-}" ]; then
  python -m scripts.migrate
fi

python -m app.mcp_server.server &
MCP_PID=$!

uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" &
API_PID=$!

cleanup() {
  kill "$MCP_PID" "$API_PID" 2>/dev/null || true
}
trap cleanup TERM INT

wait -n "$MCP_PID" "$API_PID"
EXIT_CODE=$?
cleanup
wait || true
exit "$EXIT_CODE"
