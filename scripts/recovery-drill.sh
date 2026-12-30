#!/usr/bin/env bash
# Rebuilds the stack from the repository in a separate Compose project with empty volumes.
set -euo pipefail

export COMPOSE_PROJECT_NAME=stock-recovery-drill-$$
export API_PORT=${RECOVERY_API_PORT:-18000}
export GRAFANA_PORT=${RECOVERY_GRAFANA_PORT:-13000}
export PROMETHEUS_PORT=${RECOVERY_PROMETHEUS_PORT:-19090}
export ALERTMANAGER_PORT=${RECOVERY_ALERTMANAGER_PORT:-19093}
source "$(dirname "$0")/lib.sh"

cleanup() {
  local code=$?
  trap - EXIT
  trap '' INT TERM
  if ((code != 0)); then docker compose logs --no-color --tail 30 >&2 || true; fi
  echo "Removing only the temporary project $COMPOSE_PROJECT_NAME."
  docker compose down --volumes --remove-orphans || code=1
  if ((code == 0)); then echo "Recovery drill passed."; else echo "Recovery drill FAILED." >&2; fi
  exit "$code"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

started=$SECONDS
docker compose up -d --build
bash scripts/wait-ready.sh
bash scripts/verify.sh
echo "Rebuilt from the repository and verified in $((SECONDS - started)) s, with no earlier telemetry."
