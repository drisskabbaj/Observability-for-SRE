# Observability for SRE

Diagnosing and recovering from a stock API outage using metrics, logs and traces.

A client asks a public API for the stock of a product. The API gets the answer from an internal inventory service. When inventory stops, the API stays up and returns a controlled 503.

The two services are in place. Metrics, logs and traces come next.

```mermaid
flowchart LR
    client[Client] --> api[Stock API]
    api --> inventory[Inventory service]
```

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

## Commands

| Command | Effect |
| --- | --- |
| `make up` | Start the stack, wait until it is ready and print the local URLs |
| `make test` | Run service tests and configuration checks |
| `make down` | Stop everything |

## Limits

- This is a local lab, not a production deployment. Everything runs on one machine with one copy of each service.
- There is no login or encryption, so the API port is bound to loopback.

[MIT license](LICENSE)
