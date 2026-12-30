# Recovery

## What is kept

| Event | Configuration | Telemetry and Grafana users |
| --- | --- | --- |
| Restart, or `make down` then `make up` | Kept, in Git | Kept, in named volumes |
| Volumes deleted or disk lost | Rebuilt from Git | Lost, unless backed up |

The webhook receiver keeps notifications in memory, so any restart clears them. `.env` is not in Git. Store its passwords in a password manager.

## What the drill proves

`make recovery` starts a separate Compose project with empty volumes and other ports. It then checks data sources, dashboards, rules and a new request, and deletes that project.

It proves that the monitoring configuration can be rebuilt from the repository. It does not restore old telemetry, and it does not show that the lab could survive losing its only machine.

## Back up

Stop the stack first so that the files are consistent. Keep the archive on another machine.

```bash
make down
mkdir -p artifacts/backup
for volume in prometheus-data alertmanager-data loki-data tempo-data grafana-data; do
  docker run --rm -v "observability-for-sre_$volume:/data:ro" alpine:3.22 \
    tar -C /data -czf - . > "artifacts/backup/$volume.tar.gz"
done
make up
```

The Grafana archive contains its user database, so treat it as confidential.

## Restore

This replaces the current data in the volumes. It needs the `.env` from the time of the backup.

```bash
make down
docker compose create --build
for volume in prometheus-data alertmanager-data loki-data tempo-data grafana-data; do
  gzip -t "artifacts/backup/$volume.tar.gz" || break
  docker run --rm -i -v "observability-for-sre_$volume:/data" alpine:3.22 \
    sh -c 'find /data -mindepth 1 -delete && tar -C /data -xzf -' < "artifacts/backup/$volume.tar.gz"
done
make up
```

`docker compose create` makes the volumes without starting anything, so Compose can still manage and remove them later. Grafana keeps the admin password from the backup, even if `.env` has a newer one.

## Verify

1. `make verify` passes. This checks new data.
2. In Grafana, set the time range to before the backup and check that the **Request rate** panel has data. This checks old data.
3. The **Collected history** panel on the Reliability dashboard covers the restored period.
4. `make incident` passes, so alerts still reach the webhook.
