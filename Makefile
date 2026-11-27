-include .env
export

.PHONY: help install run test lint format typecheck check up down logs extract silver load dbt pipeline docs

PORT ?= 8585
SOURCE ?= remotive

extract: ## Extract jobs into the lake (SOURCE=remotive)
	uv run python -m pipeline.run_extractor $(SOURCE)

silver: ## Build silver Parquet from today's bronze (SOURCE=remotive)
	uv run python -m pipeline.run_silver_generator $(SOURCE)

load: ## Load today's silver data into Warehouse (SOURCE=remotive)
	uv run python -m pipeline.run_loader $(SOURCE)

dbt: ## Build and test the dbt models in DuckDB
	uv run dbt build --project-dir dbt --profiles-dir dbt

pipeline: ## Run the whole pipeline: extract -> silver -> load -> dbt (SOURCE=remotive)
	$(MAKE) extract
	$(MAKE) silver
	$(MAKE) load
	$(MAKE) dbt

docs: ## Generate and serve dbt docs on http://localhost:8080
	uv run dbt docs generate --project-dir dbt --profiles-dir dbt
	uv run dbt docs serve --project-dir dbt --profiles-dir dbt --port 8080

help:
	@grep -E '^[a-z]+:.*##' $(MAKEFILE_LIST) | sed 's/:.*## /\t/'

install: ## Install dependencies and git hooks
	uv sync
	uv run pre-commit install

run: ## Run the API locally with reload
	uv run uvicorn app.main:app --reload --port $(PORT)

test: ## Run tests
	uv run pytest

lint: ## Check lint and formatting
	uv run ruff check .
	uv run ruff format --check .

format: ## Auto-fix lint issues and format code
	uv run ruff check --fix .
	uv run ruff format .

typecheck: ## Run mypy
	uv run mypy

check: lint typecheck test ## Run every check (same as CI)

up: ## Start the stack in Docker
	docker compose up -d --build

down: ## Stop the Docker stack
	docker compose down

logs: ## Follow API container logs
	docker compose logs -f api
