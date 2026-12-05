#!/usr/bin/env bash
# Run the language-sync e2e (doc 35) against a locally running api.
#
#   1. (optional) start the api yourself:  make dev      # :8080
#   2. ./scripts/e2e/run.sh
#
# Mints a dev-owner token, waits for the api to answer, then drives the node WS harness which
# traces the language data flow (PATCH /me on "device A" -> live WS frame on "device B" -> /me).
set -euo pipefail
cd "$(dirname "$0")/../.."

export API_BASE="${API_BASE:-http://localhost:8080/api/v1}"

echo "==> Waiting for api at ${API_BASE} ..."
for i in $(seq 1 30); do
  if curl -fsS "${API_BASE%/api/v1}/api/v1/health" >/dev/null 2>&1 || curl -fsS "${API_BASE}/health" >/dev/null 2>&1; then
    break
  fi
  [ "$i" = "30" ] && { echo "api not reachable — start it with 'make dev'"; exit 1; }
  sleep 1
done

echo "==> Minting dev token ..."
TOKEN_JSON="$(uv run python -m scripts.mint_dev_token)"
NJ_TOKEN="$(printf '%s' "$TOKEN_JSON" | python3 -c 'import sys,json; print(json.load(sys.stdin)["token"])')"
export NJ_TOKEN

echo "==> Running WS data-flow harness ..."
node scripts/e2e/notif_lang_e2e.mjs
