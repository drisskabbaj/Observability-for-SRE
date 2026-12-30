# Observability for SRE

Diagnosing and recovering from a stock API outage using metrics, logs and traces.

A client asks a public API for the stock of a product. The API gets the answer from an internal inventory service. When inventory stops, the API stays up and returns a controlled 503, and the monitoring stack shows why.

```mermaid
flowchart LR
    client[Client or k6] --> api[Stock API]
    api --> inventory[Inventory service]
    api -. traces and logs .-> collector[OTel Collector]
    inventory -. traces and logs .-> collector
    collector --> tempo[Tempo]
    collector --> loki[Loki]
    prometheus[Prometheus] -- scrapes --> api
    prometheus -- scrapes --> inventory
    prometheus --> alertmanager[Alertmanager] --> webhook[Webhook receiver]
    grafana[Grafana] --> prometheus
    grafana --> loki
    grafana --> tempo
```

| Component | Responsibility |
| --- | --- |
| FastAPI services | Answer stock requests and report metrics, logs and traces that share one trace ID |
| Prometheus and Alertmanager | Measure availability and latency objectives, then send burn-rate alerts |
| OpenTelemetry Collector, Loki and Tempo | Receive and store logs and traces |
| Grafana | Show the dashboards and link each error log to its trace |
| k6 and Bash | Generate traffic, run the outage drill and rebuild the stack from Git |
| Zabbix | Optional HTTP check from outside the API |

The [architecture notes](docs/architecture.md) explain the design decisions.

## Requirements

Docker with Compose v2, Bash, GNU Make, curl, jq and Python 3.11 or later with `venv`. Plan for about 4 GB of free memory and 8 GB of free disk space.

**Ubuntu or Debian:** install [Docker Engine](https://docs.docker.com/engine/install/), then:

```bash
sudo apt install make curl jq python3-venv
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

The first `make up` downloads the images and creates `.env` with random local passwords. An unknown SKU returns 404. Any valid SKU returns 503 while inventory is stopped.

## Find a failed request

Open <http://localhost:3000> and sign in as `admin` with `GRAFANA_ADMIN_PASSWORD` from `.env`. Then cause a failure:

```bash
docker compose stop inventory
curl -i http://localhost:8000/api/stock/KB-1001
docker compose start inventory
```

Go to **Dashboards > Stock API > Service overview**.

![Service overview dashboard during an inventory outage](docs/images/service-overview.png)

In **Recent errors**, expand the 503 line and select **Open trace**. The trace has a failed client span and no inventory span, because the request never arrived.

![Trace of a failed stock request](docs/images/trace.png)

The [incident runbook](docs/incident-runbook.md) covers every alert and shows the same outage in Prometheus and Alertmanager.

## Commands

| Command | Effect |
| --- | --- |
| `make up` | Start the stack, wait until it is ready and print the local URLs |
| `make test` | Run service tests, configuration checks and alert rule tests |
| `make verify` | Follow one real request through metrics, logs, traces and Grafana |
| `make load` | Run a one-minute k6 baseline and save the result in `artifacts/` |
| `make incident` | Stop inventory under traffic, check the alert, log and trace, restart it and write a report in `artifacts/` |
| `make recovery` | Rebuild the stack in a separate temporary project and verify it |
| `make zabbix` | Add the optional [Zabbix check](docs/zabbix.md) |
| `make down` | Stop everything and keep the data |
| `make sync-versions` | Copy the versions in [versions.yml](versions.yml) to the files that use them |

`make recovery` runs a second copy of the stack, so run `make down` first if memory is short. The [recovery guide](docs/recovery.md) covers backup and restore. To delete all collected data:

```bash
docker compose -f compose.yml -f compose.zabbix.yml --profile load --profile incident down --volumes
```

## Objectives

The targets are 99.9% availability and 99% of requests within 300 ms, both over 30 days. They are lab targets, not measured results. The [SLO document](docs/slo.md) defines them.

## Limits

- This is a local lab, not a production deployment. Everything runs on one machine with one copy of each service.
- Traffic inside the Compose network is not encrypted, and Prometheus and Alertmanager have no login. Published ports are bound to loopback for that reason.
- Requests that never reach the API are not counted in the objectives.
- After a drill, the longer burn-rate alerts can stay active for hours because their windows still contain the outage.
- The webhook keeps notifications in memory only. A real service would page someone.
- Every trace is kept, which would be too expensive under real traffic.

[MIT license](LICENSE)
