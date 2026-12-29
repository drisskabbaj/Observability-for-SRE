#!/usr/bin/env bash
# Waits until every service answers on its readiness endpoint.
set -euo pipefail
source "$(dirname "$0")/lib.sh"

LIMIT=${READY_TIMEOUT_SECONDS:-180}

# Runs inside the API container, because most services have no published port.
probe() {
  docker compose exec -T api python - <<'PY'
import sys
import urllib.request

ENDPOINTS = {
    "api": "http://127.0.0.1:8000/readyz",
    "inventory": "http://inventory:8001/readyz",
    "webhook": "http://webhook:8080/healthz",
    "prometheus": "http://prometheus:9090/-/ready",
    "alertmanager": "http://alertmanager:9093/-/ready",
    "collector": "http://collector:13133/",
    "loki": "http://loki:3100/ready",
    "tempo": "http://tempo:3200/ready",
    "grafana": "http://grafana:3000/api/health",
}
waiting = []
for name, url in ENDPOINTS.items():
    try:
        urllib.request.urlopen(url, timeout=2).close()
    except OSError:
        waiting.append(name)
print(" ".join(waiting))
sys.exit(bool(waiting))
PY
}

deadline=$((SECONDS + LIMIT))
last=""
until waiting=$(probe 2>/dev/null); do
  waiting=${waiting:-api}
  if [[ $waiting != "$last" ]]; then
    echo "Waiting for: $waiting"
    last=$waiting
  fi
  ((SECONDS < deadline)) || die "Not ready after ${LIMIT}s: $waiting"
  sleep 2
done
echo "All services are ready."
