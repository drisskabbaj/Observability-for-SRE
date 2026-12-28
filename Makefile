.DEFAULT_GOAL := help

.PHONY: help up test down

help:
	@echo "Targets: up test down"

.env:
	bash scripts/create-env.sh

up: .env
	docker compose up -d --build --wait
	@echo "Stock API:  http://127.0.0.1:8000/api/stock/KB-1001"
	@echo "Grafana:    http://127.0.0.1:3000 (user admin, password in .env)"
	@echo "Prometheus: http://127.0.0.1:9090"

test: .env
	bash scripts/test.sh

down: .env
	docker compose down
