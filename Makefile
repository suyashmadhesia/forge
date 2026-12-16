.PHONY: help build up down clean ps logs db-up check format lint typecheck test-unit test-integration docker-check

help: ## Show available commands
	@awk 'BEGIN {FS = ":.*## "}; /^[a-zA-Z_-]+:.*## / {printf "%-22s %s\n", $$1, $$2}' $(MAKEFILE_LIST)

build: ## Build the single Forge application image
	docker compose build

up: ## Run migrations and start PostgreSQL, API, scheduler, and worker
	docker compose up -d postgres postgres-test migrate api scheduler worker

down: ## Stop containers and retain the development database volume
	docker compose down --remove-orphans

clean: ## Stop containers and delete local database volumes
	docker compose down --volumes --remove-orphans

ps: ## Show Compose service status
	docker compose ps

logs: ## Follow Compose service logs
	docker compose logs --follow

db-up: ## Start only local and disposable-test PostgreSQL containers
	docker compose up -d postgres postgres-test

format: ## Format code and apply safe lint fixes
	uv run ruff format .
	uv run ruff check --fix .

lint: ## Check formatting and lint rules
	uv run ruff format --check .
	uv run ruff check .

typecheck: ## Run strict static type checking
	uv run mypy

test-unit: ## Run tests without external infrastructure
	uv run pytest tests/unit -v

test-integration: ## Run the real PostgreSQL smoke test in Docker
	docker compose --profile test run --rm --build test

check: lint typecheck test-unit test-integration ## Run all Sprint 0 validation

docker-check: build ## Validate the image and containerized PostgreSQL path
	docker compose --profile test run --rm test
	docker compose up -d postgres api
	docker compose exec -T api python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/health/live', timeout=5).read().decode())"
