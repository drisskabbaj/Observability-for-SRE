.DEFAULT_GOAL := help

.PHONY: help up test verify down

help:
	@echo "Targets: up test verify down"

.env:
	bash scripts/create-env.sh

up: .env
	bash scripts/start.sh

test: .env
	bash scripts/test.sh

verify:
	bash scripts/verify.sh

down: .env
	docker compose down
