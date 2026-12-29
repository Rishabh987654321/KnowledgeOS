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
(cd apps/web && API_INTERNAL_URL="$(sed -n 's/^API_INTERNAL_URL=//p' ../../.env)" \
  exec node_modules/.bin/next dev --port 3000) &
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
