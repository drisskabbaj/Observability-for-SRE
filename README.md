# Observability for SRE

Diagnosing and recovering from a stock API outage using metrics, logs and traces.

A client asks a public API for the stock of a product. The API gets the answer from an internal inventory service. When inventory stops, the API stays up and returns a controlled 503, and the monitoring stack shows why.

```mermaid
flowchart LR
    client[Client] --> api[Stock API]
    api --> inventory[Inventory service]
    api -. traces and logs .-> collector[OTel Collector]
    inventory -. traces and logs .-> collector
    collector --> tempo[Tempo]
    collector --> loki[Loki]
    prometheus[Prometheus] -- scrapes --> api
    prometheus -- scrapes --> inventory
```

| Component | Responsibility |
| --- | --- |
| FastAPI services | Answer stock requests and report metrics, logs and traces that share one trace ID |
| Prometheus | Collect request metrics from both services |
| OpenTelemetry Collector, Loki and Tempo | Receive and store logs and traces |

The [architecture notes](docs/architecture.md) explain the design decisions.

## Requirements

Docker with Compose v2, Bash, GNU Make, curl and Python 3.11 or later with `venv`.

**Ubuntu or Debian:** install [Docker Engine](https://docs.docker.com/engine/install/), then:

```bash
sudo apt install make curl python3-venv
```

**Windows:** install [Docker Desktop](https://docs.docker.com/desktop/setup/install/windows-install/) with the WSL2 backend and turn on WSL integration for your distribution. Run the same `apt` command and all commands below inside WSL. Clone the repository into the WSL file system, for example under `~/`, because access to `/mnt/c` is slow.

## Quick start

```bash
git clone https://github.com/drisskabbaj/Observability-for-SRE.git
cd Observability-for-SRE
make up
curl http://localhost:8000/api/stock/KB-1001
```

```json
{"sku":"KB-1001","name":"Mechanical keyboard","quantity":42}
```

The first `make up` downloads the images. An unknown SKU returns 404. Any valid SKU returns 503 while inventory is stopped.

## Try an outage

```bash
docker compose stop inventory
curl -i http://localhost:8000/api/stock/KB-1001
docker compose start inventory
```

The request returns 503 while inventory is stopped. The API itself stays up.

Open <http://localhost:9090> and run this query. The failed call is counted as `connection_error`:

```promql
sum by (outcome) (increase(dependency_requests_total[5m]))
```

Logs and traces are already stored. Grafana, to look at them, comes next.

## Commands

| Command | Effect |
| --- | --- |
| `make up` | Start the stack, wait until it is ready and print the local URLs |
| `make test` | Run service tests and configuration checks |
| `make down` | Stop everything and keep the data |

To delete all collected data:

```bash
docker compose down --volumes
```

## Limits

- This is a local lab, not a production deployment. Everything runs on one machine with one copy of each service.
- Traffic inside the Compose network is not encrypted, and Prometheus has no login. Published ports are bound to loopback for that reason.
- Every trace is kept, which would be too expensive under real traffic.

[MIT license](LICENSE)
