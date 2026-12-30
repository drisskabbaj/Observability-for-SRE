#!/usr/bin/env bash
# Runs the service tests, configuration checks and alert rule tests.
set -euo pipefail
cd "$(dirname "$0")/.."

python3 scripts/versions.py check
python3 -m venv .venv
.venv/bin/pip install --quiet --disable-pip-version-check -r tests/requirements.txt

echo "Service tests"
.venv/bin/python -m pytest -q tests

echo "Files and scripts"
docker compose --profile load --profile incident config --quiet
docker compose -f compose.yml -f compose.zabbix.yml config --quiet
.venv/bin/yamllint --strict .
for file in observability/grafana/dashboards/*.json; do
  python3 -m json.tool "$file" >/dev/null
done
.venv/bin/shellcheck -x -P SCRIPTDIR scripts/*.sh

# Each tool checks its own configuration with the image the stack uses.
tool() { docker compose run --rm --no-deps -T -v "$PWD:/work:ro" "$@"; }

echo "Service configuration"
tool --entrypoint promtool prometheus check config /etc/prometheus/prometheus.yml
tool --entrypoint amtool alertmanager check-config /etc/alertmanager/alertmanager.yml
tool collector validate --config=/etc/otelcol-contrib/config.yaml
tool loki -config.file=/etc/loki/loki.yml -verify-config
tool tempo -config.file=/etc/tempo/tempo.yml -config.verify=true
for script in baseline incident; do
  tool k6 inspect "/load/$script.js" >/dev/null
done

echo "Alert rules"
tool -w /work/tests --entrypoint promtool prometheus test rules rules.test.yml
echo "All tests passed."
