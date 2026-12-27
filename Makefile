.DEFAULT_GOAL := help

.PHONY: help up test down

help:
	@echo "Targets: up test down"

up:
	docker compose up -d --build --wait
	@echo "Stock API:  http://127.0.0.1:8000/api/stock/KB-1001"
	@echo "Prometheus: http://127.0.0.1:9090"

test:
	bash scripts/test.sh

down:
	docker compose down
