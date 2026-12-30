# Incident runbook

Run commands from the repository root. Run PromQL in Grafana under **Explore > Prometheus** or at <http://localhost:9090>.

## Find the trace of a failed request

**In Grafana:** open **Explore > Loki** and run:

```logql
{service_name="stock-api"} | http_response_status_code >= 500
```

Expand a line and select **Open trace**. In the trace view, **Related logs** leads back to the logs of the same request.

**With the API:**

```bash
source scripts/lib.sh
trace_id=$(loki '{service_name="stock-api"} | http_response_status_code >= 500' 1h | jq -r '.[0].stream.trace_id')
tempo_trace "$trace_id"
```

How to read the result:

| Spans | Meaning |
| --- | --- |
| Failed client span, no inventory span | The request never reached inventory. It is stopped or unreachable. |
| Failed client span with a timeout, and an inventory span | Inventory received the request but answered too slowly. |
| Inventory span with an error | Inventory failed while handling the request. |

## During an outage

With inventory stopped, Prometheus shows which alerts are firing at <http://localhost:9090/alerts>:

![Firing alerts in Prometheus](images/prometheus.png)

Alertmanager shows what it sent to the webhook at <http://localhost:9093>:

![Active alerts in Alertmanager](images/alertmanager.png)

## LabStockApiErrorsShortWindow

- **First check:** `docker compose ps --all inventory`
- **Query:** `sum by (outcome) (rate(dependency_requests_total[1m]))`
- **Likely cause:** inventory is stopped. `connection_error` means unreachable, `timeout` means too slow and `bad_response` means it answered with an error.
- **Recover:** `docker compose start inventory`
- **Verify:** `curl -i http://localhost:8000/api/stock/KB-1001` returns 200, and the alert resolves within about two minutes.

## StockApiAvailabilityBurnFast

- **First check:** `curl -i http://localhost:8000/readyz`. A 503 points to inventory.
- **Query:** `slo:burn_rate:5m{slo="availability"}` shows whether errors are still happening.
- **Likely cause:** a dependency outage or a faulty release.
- **Recover:** `docker compose start inventory` if it is stopped. If a change caused it, revert the change and run `make up`.
- **Verify:** the five-minute burn rate falls below 14.4 and `make verify` passes.

## StockApiAvailabilityBurnMedium

- **First check:** the **5xx ratio** panel over the last six hours. Is it steady or in bursts?
- **Query:** `sum by (status) (increase(http_requests_total{service="stock-api",route="/api/stock/{sku}"}[30m]))`
- **Likely cause:** a dependency that fails part of the time, or restarts repeatedly.
- **Recover:** read `docker compose logs --since 30m inventory`, fix the cause and restart it with `docker compose restart inventory`.
- **Verify:** `slo:burn_rate:30m{slo="availability"}` falls below 6.

## StockApiAvailabilityBurnSlow

- **First check:** the **Availability burn rate** panel. After a drill or a short outage, this alert stays active while the six-hour window still contains it.
- **Query:** `slo:burn_rate:6h{slo="availability"}`
- **Likely cause:** a recent outage, or a low but constant error rate.
- **Recover:** if the five-minute rate is 0, there is nothing to restart. Otherwise find the failing requests with the trace steps above.
- **Verify:** the six-hour burn rate falls and stays below 1.

## StockApiLatencyBurnFast

- **First check:** the availability alerts. A 5xx also counts against latency, so if both fire, handle availability first.
- **Query:** `service:http_latency_p95_seconds:rate1m` compares both services.
- **Likely cause:** if both services are slow, inventory is the source. If only the API is slow, check its CPU with `docker stats --no-stream`.
- **Recover:** stop heavy load on the machine, then run `docker compose restart inventory`.
- **Verify:** `slo:burn_rate:5m{slo="latency"}` falls below 14.4.

## StockApiLatencyBurnMedium

- **First check:** the **p95 latency** panel over the last six hours.
- **Query:** `sum by (outcome) (increase(dependency_requests_total[30m]))`. Timeouts point to a slow inventory service.
- **Likely cause:** a slow dependency or not enough CPU on the machine.
- **Recover:** free up CPU, or restart the slow service with `docker compose restart inventory`.
- **Verify:** `slo:burn_rate:30m{slo="latency"}` falls below 6.

## StockApiLatencyBurnSlow

- **First check:** the **Latency burn rate** panel for an earlier outage that is still inside the window.
- **Query:** `slo:burn_rate:6h{slo="latency"}`
- **Likely cause:** an earlier outage, or a slowdown that affects a small share of requests.
- **Recover:** if the five-minute rate is 0, there is nothing to restart. Otherwise compare slow traces in **Explore > Tempo** with `{ resource.service.name = "stock-api" && duration > 300ms }`.
- **Verify:** the six-hour burn rate falls and stays below 1.

## TargetDown

- **First check:** `docker compose ps --all` for the service named in the alert.
- **Query:** `up == 0`
- **Likely cause:** the container is stopped, or it is restarting after a configuration error.
- **Recover:** read `docker compose logs --tail 50 SERVICE`, fix any error, then run `docker compose up -d SERVICE`. The `stock-api` job runs in the service named `api`.
- **Verify:** `up` is 1 for every job.

## TargetMissing

- **First check:** <http://localhost:9090/targets>. The job is not listed.
- **Query:** `absent(up{job="inventory"})`
- **Likely cause:** the job was removed or renamed in `observability/prometheus/prometheus.yml`.
- **Recover:** restore the job, then run `docker compose restart prometheus`.
- **Verify:** `make verify` reports all 7 targets.
