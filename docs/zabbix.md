# Zabbix check

Zabbix adds an outside-in HTTP check. It does not repeat the Prometheus metrics.

## Set up

1. Run `make zabbix`, then open <http://localhost:8081>. The database takes a minute or two to initialize.
2. Sign in as `Admin` with the password `zabbix` and change it under **User settings > Profile**. The port is only reachable from your machine.
3. Under **Data collection > Templates**, select **Import** and choose `observability/zabbix/stock-api-template.yaml`.
4. Under **Data collection > Hosts**, create a host named `stock-api`, add it to any host group and link the template **Stock API availability**. No interface is needed.
5. The macro `{$STOCK_API.URL}` is `http://api:8000`. Override it on the host to check another address.
6. To test it, run `docker compose stop inventory`. After three failed checks, the problem appears under **Monitoring > Problems**. Run `docker compose start inventory` to clear it.

![Zabbix problem while inventory is stopped](images/zabbix.png)

## Remove

To remove Zabbix but keep the rest of the stack, including its data:

```bash
docker compose -f compose.yml -f compose.zabbix.yml rm --stop --force --volumes zabbix-web zabbix-server zabbix-db
docker volume rm observability-for-sre_zabbix-db-data
```
