#!/usr/bin/env bash
# Sends one request with a known trace ID and follows it through every signal.
set -euo pipefail
source "$(dirname "$0")/lib.sh"

SKU=KB-1001
ok() { echo "ok    $*"; }

requests_seen() {
  prom "sum(http_requests_total{service=\"stock-api\",route=\"$STOCK_ROUTE\",status=\"200\"})"
}
counter_increased() {
  local value
  value=$(requests_seen) && ((value > before)) && echo "$value"
}
trace_complete() {
  local spans
  spans=$(tempo_trace "$trace_id") &&
    jq -e '(map(.service) | unique) == ["inventory", "stock-api"]' <<<"$spans" >/dev/null &&
    echo "$spans"
}
targets_up() {
  local up
  up=$(prom 'count(up == 1)') && ((up == 7)) && echo "$up"
}

targets=$(poll 60 "all 7 scrape targets up" targets_up)
ok "Prometheus scrapes all $targets targets"

before=$(poll 30 "request counter" requests_seen)
trace_id=$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')
span_id=$(od -An -N8 -tx1 /dev/urandom | tr -d ' \n')
body=$(curl -fsS --max-time 5 --noproxy '*' -H "traceparent: 00-$trace_id-$span_id-01" \
  "$API_URL/api/stock/$SKU")
jq -e --arg sku "$SKU" '.sku == $sku and (.quantity | type == "number")' <<<"$body" >/dev/null ||
  die "Unexpected response: $body"
ok "Request returned $body"

after=$(poll 30 "request counter above $before" counter_increased)
ok "Metric http_requests_total went from $before to $after"

logs=$(poll 60 "log for trace $trace_id" loki "{service_name=\"stock-api\"} | trace_id=\"$trace_id\"")
jq -e --arg route "$STOCK_ROUTE" '.[0].stream |
  .http_route == $route and .http_response_status_code == "200" and .severity_text == "INFO" and
  (.duration_seconds | tonumber) > 0 and (.span_id | length) == 16' <<<"$logs" >/dev/null ||
  die "Log is missing expected fields: $(jq -c '.[0].stream' <<<"$logs")"
ok "Log found in Loki with route, status, duration, trace ID and span ID"

spans=$(poll 60 "trace $trace_id with both services" trace_complete)
ok "Trace $trace_id has $(jq length <<<"$spans") spans across both services"

for uid in prometheus loki tempo; do
  poll 30 "$uid data source" grafana "/api/datasources/uid/$uid/health" >/dev/null
  ok "Grafana data source: $uid"
done
for uid in service-overview reliability; do
  title=$(poll 30 "$uid dashboard" grafana "/api/dashboards/uid/$uid" | jq -er .dashboard.title)
  ok "Grafana dashboard: $title"
done

rules=$(grafana /api/datasources/proxy/uid/prometheus/api/v1/rules)
jq -e '[.data.groups[].rules[] | select(.health == "err")] | length == 0' <<<"$rules" >/dev/null ||
  die "Some Prometheus rules fail to evaluate"
ok "Prometheus loaded $(jq '[.data.groups[].rules[]] | length' <<<"$rules") rules without errors"
[[ $(prom prometheus_notifications_alertmanagers_discovered) == 1 ]] || die "Alertmanager is not connected"
ok "Prometheus is connected to Alertmanager"
echo "Verification passed."
