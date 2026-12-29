#!/usr/bin/env bash
# Stops the local inventory container under traffic, checks detection, then recovers.
# The single-quoted jq programs use jq variables, not shell variables.
# shellcheck disable=SC2016
set -euo pipefail
source "$(dirname "$0")/lib.sh"

ALERT=LabStockApiErrorsShortWindow
SKU=KB-1001

endpoint=${DOCKER_HOST:-$(docker context inspect --format '{{.Endpoints.docker.Host}}')}
[[ $endpoint =~ ^(unix|npipe):// ]] || die "Refusing to run against a remote Docker host: $endpoint"

mkdir -p artifacts
stamp=$(date -u +%Y%m%dT%H%M%SZ)
DATA=artifacts/incident-$stamp.json
REPORT=artifacts/incident-$stamp.md
echo '{"timeline": [], "evidence": {}}' >"$DATA"

inventory_stopped=false
traffic_started=false

update() { jq "$@" "$DATA" >"$DATA.tmp" && mv "$DATA.tmp" "$DATA"; }
# event ACTION|OBSERVATION TEXT [TIME]
event() {
  local at=${3:-$(now)}
  update --arg at "$at" --arg kind "$1" --arg text "$2" '.timeline += [{at: $at, kind: $kind, text: $text}]'
  echo "$at  $2"
}
evidence() { update --arg key "$1" --argjson value "$2" '.evidence[$key] = $value'; }

finish() {
  local code=$?
  trap - EXIT
  trap '' INT TERM
  set +e
  if $inventory_stopped; then
    echo "Restoring the inventory service."
    if docker compose start inventory; then
      event action "Cleanup restarted the inventory service"
      if poll 60 "HTTP 200 after cleanup" returns 200 >/dev/null; then
        event observation "The public API returned HTTP 200 after cleanup"
      else
        code=1
      fi
    else
      echo "Could not restart inventory. Run: docker compose start inventory" >&2
      code=1
    fi
  fi
  if $traffic_started; then docker compose stop traffic >/dev/null 2>&1; fi
  python3 scripts/export-report.py "$DATA" "$REPORT" || code=$((code ? code : 1))
  if ((code == 0)); then echo "Incident drill passed."; else echo "Incident drill FAILED." >&2; fi
  exit "$code"
}
trap finish EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

request() {
  curl -sS --max-time 5 --noproxy '*' -w '\n{"status": %{http_code}, "seconds": %{time_total}}' \
    "$API_URL/api/stock/$SKU" | jq -cs '.[1] + {body: .[0]}'
}
returns() { request | jq -ce --argjson status "$1" 'select(.status == $status)'; }

no_active_alert() {
  [[ $(prom "count(ALERTS{alertname=\"$ALERT\"}) or vector(0)") == 0 ]]
}
baseline() {
  # Wait until the one-minute window holds only traffic from this drill.
  ((SECONDS - traffic_since >= 65)) || return 1
  local rate errors p95
  rate=$(prom 'service:http_requests:rate1m{service="stock-api"}') &&
    errors=$(prom 'service:http_error_ratio:rate1m{service="stock-api"}') &&
    p95=$(prom 'service:http_latency_p95_seconds:rate1m{service="stock-api"}') &&
    jq -cen --argjson rate "$rate" --argjson errors "$errors" --argjson p95 "$p95" \
      '{request_rate: $rate, error_ratio: $errors, p95_seconds: $p95} |
       select(.request_rate > 3 and .error_ratio == 0)'
}
high_error_ratio() {
  local value
  value=$(prom 'service:http_error_ratio:rate1m{service="stock-api"}') &&
    jq -cen --argjson value "$value" '{error_ratio: $value} | select(.error_ratio > 0.05)'
}
notified() {
  notifications | jq -ce --arg alert "$ALERT" --arg status "$1" --arg since "$2" \
    '[.[] | select(.labels.alertname == $alert and .status == $status and
      .received_at[:23] >= $since[:23])] | first // empty'
}
error_log() {
  # Only accept logs written after the fault, so that an older incident cannot match.
  loki '{service_name="stock-api"} | http_response_status_code="503" | trace_id!=""' 5m |
    jq -ce --arg since "$(date -u -d "$fault_at" +%s%N)" \
      '[.[] | .stream as $s | .values[] | select(.[0] > $since) |
        {timestamp_ns: .[0], message: .[1], severity: $s.severity_text, route: $s.http_route,
         status: $s.http_response_status_code, error_type: $s.error_type,
         duration_seconds: $s.duration_seconds, trace_id: $s.trace_id, span_id: $s.span_id}] |
       first // empty'
}
failed_trace() {
  # The API must show a failed client call. Inventory was down, so it must have no span.
  tempo_trace "$trace_id" | jq -ce 'select(
    any(.[]; .service == "stock-api" and .kind == "SPAN_KIND_CLIENT" and .status == "STATUS_CODE_ERROR")
    and all(.[]; .service != "inventory"))'
}
traffic_summary() {
  docker compose logs --no-log-prefix --no-color traffic | sed -n 's/^.*TRAFFIC_SUMMARY //p' | tail -n 1 | jq -ce .
}

bash scripts/wait-ready.sh
poll 120 "no active $ALERT alert" no_active_alert
event observation "All services are ready and the lab alert is inactive"

traffic_started=true
docker compose --profile incident up -d --no-deps --force-recreate traffic
traffic_since=$SECONDS
event action "Started steady k6 traffic"
evidence baseline "$(poll 120 "healthy baseline" baseline)"
event observation "Recorded a healthy baseline"

fault_at=$(now)
inventory_stopped=true
event action "Injected fault: stopping the inventory container" "$fault_at"
docker compose stop inventory

symptom=$(poll 30 "HTTP 503 from the public API" returns 503)
first_failure_at=$(now)
evidence symptom "$symptom"
event observation "The public API returned HTTP 503" "$first_failure_at"
curl -fsS --max-time 5 --noproxy '*' "$API_URL/healthz" >/dev/null || die "The API process is not healthy"
event observation "The API process stayed healthy"

evidence metric "$(poll 60 "5xx ratio above 5%" high_error_ratio)"
event observation "Prometheus recorded a 5xx ratio above 5%"

firing=$(poll 120 "firing notification" notified firing "$fault_at")
evidence firing "$firing"
event observation "The webhook received the firing $ALERT alert" "$(jq -r .received_at <<<"$firing")"

log=$(poll 60 "error log in Loki" error_log)
evidence log "$log"
trace_id=$(jq -r .trace_id <<<"$log")
event observation "Found a matching error log in Loki"
evidence trace "$(poll 60 "trace $trace_id in Tempo" failed_trace)"
event observation "Found its trace in Tempo, with a failed client span and no inventory span"

restart_at=$(now)
event action "Restarting the inventory service" "$restart_at"
docker compose start inventory
inventory_stopped=false
evidence recovery "$(poll 60 "HTTP 200 from the public API" returns 200)"
recovered_at=$(now)
event observation "The public API returned HTTP 200 again" "$recovered_at"

resolved=$(poll 180 "resolved notification" notified resolved "$restart_at")
evidence resolved "$resolved"
event observation "The webhook received the resolved notification" "$(jq -r .received_at <<<"$resolved")"

docker compose stop traffic
traffic_started=false
summary=$(poll 20 "k6 traffic summary" traffic_summary)
evidence traffic "$summary"
event action "Stopped the k6 traffic"

update --arg fault "$fault_at" --arg failure "$first_failure_at" --arg restart "$restart_at" \
  --arg recovered "$recovered_at" \
  '.times = {fault: $fault, first_failure: $failure, restart: $restart, recovered: $recovered}'

jq -e '.unexpected == 0 and .status_200 > 0 and .status_503 > 0' <<<"$summary" >/dev/null ||
  die "Traffic saw unexpected responses: $summary"
