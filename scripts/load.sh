#!/usr/bin/env bash
# Runs the k6 baseline and saves the result, even when a threshold fails.
set -euo pipefail
source "$(dirname "$0")/lib.sh"

mkdir -p artifacts
report=artifacts/load-$(date -u +%Y%m%dT%H%M%SZ).json
code=0
docker compose run --rm --no-deps -T k6 > "$report" || code=$?
cat "$report"
echo "Saved to $report"
exit "$code"
