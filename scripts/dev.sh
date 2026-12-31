#!/bin/bash
# Runs the web app, API and worker together. Ctrl-C, or any of them exiting, stops all three.
set -uo pipefail
cd "$(dirname "$0")/.."

pids=()
stop() {
  trap - EXIT INT TERM
  kill "${pids[@]}" 2>/dev/null
  wait
}
trap stop EXIT
trap 'exit 0' INT TERM

.venv/bin/uvicorn app.main:create_app --factory --port 8000 \
  --reload --reload-dir apps/api --reload-dir packages &
pids+=($!)
.venv/bin/python -m worker.main &
pids+=($!)
# Pass only what the web app needs, not the database passwords.
web_env=()
while IFS= read -r line; do web_env+=("$line"); done \
  < <(grep -E '^(APP_URL|API_INTERNAL_URL|SUPABASE_URL|SUPABASE_PUBLISHABLE_KEY|WORKSPACE_DOMAIN|SIGNUP_CODE)=' .env
    sed -n 's/^S3_ENDPOINT_URL=/STORAGE_URL=/p' .env)
(cd apps/web && exec env "${web_env[@]}" node_modules/.bin/next dev --port 3000) &
pids+=($!)

while true; do
  for pid in "${pids[@]}"; do
    if ! kill -0 "$pid" 2>/dev/null; then
      echo "A process stopped, so shutting down the rest" >&2
      exit 1
    fi
  done
  sleep 1
done
