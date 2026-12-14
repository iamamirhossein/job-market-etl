-include .env
export

.PHONY: help install run test lint format typecheck check up down logs extract silver load dbt pipeline docs airflow-install airflow-setup airflow

PORT ?= 8585
SOURCE ?= remotive

extract: ## Extract jobs into the lake (SOURCE=remotive)
	uv run python -m pipeline.run_extractor $(SOURCE)

silver: ## Build silver Parquet from today's bronze (SOURCE=remotive)
	uv run python -m pipeline.run_silver_generator $(SOURCE) $(if $(DATE),--date $(DATE))

load: ## Load today's silver data into Warehouse (SOURCE=remotive)
	uv run python -m pipeline.run_loader $(SOURCE) $(if $(DATE),--date $(DATE))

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

# --- Airflow: runs in its own virtualenv, separate from the project's dependencies
AIRFLOW_VERSION ?= 3.4.1
AIRFLOW_PYTHON ?= 3.12
AIRFLOW_VENV := .airflow/venv
AIRFLOW_HOME := $(CURDIR)/.airflow
AIRFLOW__CORE__DAGS_FOLDER := $(CURDIR)/dags
AIRFLOW__CORE__LOAD_EXAMPLES := False
AIRFLOW__API__PORT := 8081
JOB_MARKET_DIR := $(CURDIR)

airflow-install: ## Install Airflow in .airflow/venv, pinned with the official constraints
	uv venv --allow-existing --python $(AIRFLOW_PYTHON) $(AIRFLOW_VENV)
	uv pip install --python $(AIRFLOW_VENV) "apache-airflow==$(AIRFLOW_VERSION)" \
		--constraint "https://raw.githubusercontent.com/apache/airflow/constraints-$(AIRFLOW_VERSION)/constraints-$(AIRFLOW_PYTHON).txt"

airflow-setup: ## Create Airflow's database and the single-writer DuckDB pool
	$(AIRFLOW_VENV)/bin/airflow db migrate
	$(AIRFLOW_VENV)/bin/airflow pools set duckdb_writer 1 "DuckDB allows one writer at a time"

airflow: ## Run Airflow (scheduler + UI on http://localhost:8081)
	PATH="$(CURDIR)/$(AIRFLOW_VENV)/bin:$$PATH" airflow standalone
