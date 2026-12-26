#!/usr/bin/env bash
# Runs the service tests and configuration checks.
set -euo pipefail
cd "$(dirname "$0")/.."

python3 -m venv .venv
.venv/bin/pip install --quiet --disable-pip-version-check -r tests/requirements.txt

echo "Service tests"
.venv/bin/python -m pytest -q tests

echo "Files and scripts"
docker compose config --quiet
.venv/bin/yamllint --strict .
.venv/bin/shellcheck scripts/*.sh
echo "All tests passed."
