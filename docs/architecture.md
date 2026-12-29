# Architecture decisions

The [README](../README.md) has the diagram.

## Request path

The API and inventory run from one image with one worker each. A single worker keeps the Prometheus counters in one process, so no shared metric storage is needed.

Each call to inventory has a one-second limit per network operation and a cap of 1.5 seconds overall. The second limit matters because an HTTP client timeout does not stop a response that arrives one byte at a time.

The API health check uses `/healthz`, not `/readyz`. If it used readiness, an inventory outage would also mark the API as unhealthy, although it is working as designed by returning 503.

There is no endpoint that injects faults. The drill stops a container, so the public API has no feature that could be abused.

## Telemetry path

| Signal | Path | Reason |
| --- | --- | --- |
| Metrics | Prometheus scrapes `/metrics` | A failed scrape is itself a signal that the target is down |
| Traces | OTLP to the Collector, then Tempo | The services do not need to know the storage backend |
| Logs | OTLP to the Collector, then Loki | The log keeps the trace ID and span ID of its request |

Metrics do not pass through the Collector, so a Collector failure does not hide an outage.

**Labels.** Metrics use service, method, route template and status. The SKU and trace ID are left out because every new value would create a new series. Unknown paths share the label `unmatched`, and unknown methods share `OTHER`.

**Zeroed series.** The services create their expected series at zero on startup. Without that, `increase()` would miss the first error after a restart.

**Log fields.** Loki indexes only resource attributes such as `service_name`. Request fields are stored as structured metadata, where dots become underscores: `http.response.status_code` becomes `http_response_status_code`. The trace ID is also structured metadata, not an index label.

**Failed calls.** When inventory is stopped, a trace has an API server span and a failed client span. It has no inventory span because nothing received the request. That gap is evidence, not lost data.

**Health checks** and scrapes create no spans or logs and are left out of the objectives.

## Storage

Each stateful service has its own named volume.

| Service | Retention |
| --- | --- |
| Prometheus | 35 days or 5 GB, whichever comes first |
| Loki | 7 days |
| Tempo | 7 days |

Prometheus keeps more than 30 days so that the objective window can fill. If the 5 GB limit is reached first, the window is shorter. The **Collected history** panel shows the real period.

## Network

Only the API, Grafana, Prometheus and Alertmanager publish ports, all on `127.0.0.1`. Inventory, the Collector, Loki, Tempo and the webhook are reachable only inside the Compose network.

Loki and Tempo images contain no shell, so Compose cannot run a health check inside them. `scripts/wait-ready.sh` checks every readiness endpoint from the API container instead.
