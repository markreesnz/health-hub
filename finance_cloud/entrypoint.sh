#!/bin/sh
# Cloud entrypoint: the Finance app (Akahu sync, current state, daily snapshots) on loopback,
# and the Finance MCP connector on the public port behind single-user OAuth.
set -eu
: "${PUBLIC_URL:?set PUBLIC_URL}"
DATA=${DATA_DIR:-/data}
umask 077
mkdir -p "$DATA/financial/backups" "$DATA/finance_connector/planning" "$DATA/finance_connector/edit-backups" "$DATA/jobs" "$DATA/auth"

python3 - "$DATA" <<'PY'
import json, sys
json.dump({'finance_url': 'http://127.0.0.1:8765', 'jobs_dir': sys.argv[1] + '/jobs'}, open(sys.argv[1] + '/connection.json', 'w'))
PY

# The Finance app rebuilds state from backups when current-state.json is missing. In the
# cloud that would mean starting from nothing, so it waits for the imported copy instead.
if [ -s "$DATA/financial/current-state.json" ]; then
  (
    cd /finance-app
    while true; do
      env -u GITHUB_CLIENT_ID -u GITHUB_CLIENT_SECRET FIN_HOST=127.0.0.1 FIN_PORT=8765 FIN_DATA_DIR="$DATA/financial" ADDON=1 TZ=Pacific/Auckland python3 akahu-proxy.py || true
      echo "[finance-cloud] Finance app stopped; restarting in 5 s"
      sleep 5
    done
  ) &
  for i in $(seq 1 30); do
    if python3 -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8765/status',timeout=2)" 2>/dev/null; then
      echo "[finance-cloud] Finance app is up"; break
    fi
    sleep 1
  done
else
  echo "[finance-cloud] No imported data yet: run import_data.py, then restart. The connector will report Finance as unavailable."
fi

export FINANCE_CONFIG="$DATA/connection.json"
export FINANCE_PLANNING_DIR="$DATA/finance_connector/planning"
export FINANCE_EDIT_BACKUP_DIR="$DATA/finance_connector/edit-backups"
export AUTH_STATE_FILE="$DATA/auth/state.json"
export FINANCE_AUTH=oauth
cd /app
# The connector never needs the bank tokens.
exec env -u AKAHU_APP_TOKEN -u AKAHU_USER_TOKEN python3 server.py cloud
