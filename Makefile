.DEFAULT_GOAL := help
ALL_FILES := docker compose -f compose.yml -f compose.zabbix.yml

.PHONY: help sync-versions up test verify load incident recovery zabbix down

help:
	@echo "Targets: up test verify load incident recovery zabbix down sync-versions"

sync-versions:
	python3 scripts/versions.py sync

.env:
	bash scripts/create-env.sh

up: .env
	bash scripts/start.sh

test: .env
	bash scripts/test.sh

verify load incident:
	bash scripts/$@.sh

recovery: .env
	bash scripts/recovery-drill.sh

zabbix: .env
	$(ALL_FILES) up -d --build
	@echo "Zabbix is starting. Next steps: docs/zabbix.md"

# Stops every optional service too. Volumes are kept.
down: .env
	$(ALL_FILES) --profile load --profile incident down
