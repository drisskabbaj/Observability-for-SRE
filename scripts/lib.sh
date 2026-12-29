# Shared helpers. Source this file, do not run it.
# shellcheck shell=bash

cd "$(dirname "${BASH_SOURCE[0]}")/.." || exit 1

die() { echo "ERROR: $*" >&2; exit 1; }

# Same precedence as Compose: shell environment, then .env, then the default.
setting() {
  local value=${!1:-}
  if [[ -z $value && -f .env ]]; then
    value=$(sed -n "s/^$1=//p" .env | tail -n 1)
  fi
  echo "${value:-$2}"
}

for tool in docker curl jq; do
  command -v "$tool" >/dev/null || die "$tool is required"
done

API_URL=http://127.0.0.1:$(setting API_PORT 8000)
GRAFANA_URL=http://127.0.0.1:$(setting GRAFANA_PORT 3000)
GRAFANA_PASSWORD=$(setting GRAFANA_ADMIN_PASSWORD "")
STOCK_ROUTE='/api/stock/{sku}'
export API_URL STOCK_ROUTE

now() { date -u +%Y-%m-%dT%H:%M:%S.%3NZ; }

# poll SECONDS DESCRIPTION COMMAND...  Prints the output of the first success.
poll() {
  local limit=$1 what=$2 output
  shift 2
  local deadline=$((SECONDS + limit))
  while true; do
    if output=$("$@" 2>/dev/null); then
      [[ -z $output ]] || echo "$output"
      return 0
    fi
    if ((SECONDS >= deadline)); then
      echo "Timed out after ${limit}s: $what" >&2
      return 1
    fi
    sleep 1
  done
}

# The password goes through a file descriptor so that it never shows in the process list.
grafana() {
  local path=$1
  shift
  curl -fsS --max-time 10 --noproxy '*' \
    -K <(printf 'user = "admin:%s"\n' "$GRAFANA_PASSWORD") "$@" "$GRAFANA_URL$path"
}

# Queries go through the Grafana data source proxy, which also proves the data sources work.
prom() {
  grafana /api/datasources/proxy/uid/prometheus/api/v1/query -G --data-urlencode "query=$1" |
    jq -er '.data.result[0].value[1]'
}

loki() {
  grafana /api/datasources/proxy/uid/loki/loki/api/v1/query_range -G \
    --data-urlencode "query=$1" --data-urlencode "since=${2:-15m}" --data-urlencode limit=20 |
    jq -e 'select(.data.result | length > 0) | .data.result'
}

tempo_trace() {
  grafana "/api/datasources/proxy/uid/tempo/api/v2/traces/$1" -H 'Accept: application/json' |
    jq -e '[.trace.resourceSpans[] |
      (.resource.attributes[] | select(.key == "service.name").value.stringValue) as $service |
      .scopeSpans[].spans[] |
      {service: $service, name, kind, status: (.status.code // "STATUS_CODE_UNSET"),
       exceptions: [.events[]? | select(.name == "exception") | .attributes[] |
         select(.key == "exception.type").value.stringValue]}] | select(length > 0)'
}

notifications() {
  docker compose exec -T webhook python -c \
    "import urllib.request as r; print(r.urlopen('http://127.0.0.1:8080/alerts', timeout=3).read().decode())"
}
