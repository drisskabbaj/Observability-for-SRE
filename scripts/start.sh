#!/usr/bin/env bash
# Starts the stack, waits until it is ready and prints the local URLs.
set -euo pipefail
source "$(dirname "$0")/lib.sh"

docker compose up -d --build
bash scripts/wait-ready.sh
echo "Stock API:    $API_URL/api/stock/KB-1001"
echo "Grafana:      $GRAFANA_URL (user admin, password in .env)"
echo "Prometheus:   http://127.0.0.1:$(setting PROMETHEUS_PORT 9090)"
echo "Alertmanager: http://127.0.0.1:$(setting ALERTMANAGER_PORT 9093)"
