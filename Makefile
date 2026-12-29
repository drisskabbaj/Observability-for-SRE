.DEFAULT_GOAL := help

.PHONY: help up test verify load down

help:
	@echo "Targets: up test verify load down"

.env:
	bash scripts/create-env.sh

up: .env
	bash scripts/start.sh

test: .env
	bash scripts/test.sh

verify load:
	bash scripts/$@.sh

# Stops every optional service too. Volumes are kept.
down: .env
	docker compose --profile load down
