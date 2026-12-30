.DEFAULT_GOAL := help

.PHONY: help up test verify load incident recovery down

help:
	@echo "Targets: up test verify load incident recovery down"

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

# Stops every optional service too. Volumes are kept.
down: .env
	docker compose --profile load --profile incident down
