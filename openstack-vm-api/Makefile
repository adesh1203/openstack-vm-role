.PHONY: help install dev test lint format clean docker-build docker-up docker-down

PYTHON  := python3
PIP     := pip3
APP     := app.main:app
PORT    := 8000

help:           ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) \
	  | awk 'BEGIN {FS = ":.*?## "}; {printf "\033[36m%-20s\033[0m %s\n", $$1, $$2}'

# ── Local development ─────────────────────────────────────────────────────────
install:        ## Install dependencies
	$(PIP) install -r requirements.txt

dev:            ## Run API with hot-reload
	uvicorn $(APP) --reload --host 0.0.0.0 --port $(PORT)

# ── Quality ───────────────────────────────────────────────────────────────────
test:           ## Run test suite with coverage
	pytest

test-fast:      ## Run tests without coverage (faster)
	pytest --no-cov -q

lint:           ## Run ruff linter
	ruff check app/ tests/

format:         ## Auto-format with ruff
	ruff format app/ tests/

typecheck:      ## Run mypy type checking
	mypy app/ --ignore-missing-imports

qa: lint typecheck test  ## Run all quality checks

# ── Docker ────────────────────────────────────────────────────────────────────
docker-build:   ## Build Docker image
	docker build -t vm-api:local .

docker-up:      ## Start all services (API only, no DevStack)
	docker compose up -d api

docker-up-full: ## Start all services including DevStack
	docker compose --profile full up -d

docker-up-obs:  ## Start with observability stack
	docker compose --profile observability up -d

docker-down:    ## Stop all containers
	docker compose down

docker-logs:    ## Tail API logs
	docker compose logs -f api

# ── Utilities ─────────────────────────────────────────────────────────────────
clean:          ## Remove build artifacts
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null; true
	find . -type d -name .pytest_cache -exec rm -rf {} + 2>/dev/null; true
	find . -type d -name htmlcov -exec rm -rf {} + 2>/dev/null; true
	find . -name "*.pyc" -delete

env-setup:      ## Copy .env.example to .env (skip if exists)
	@test -f .env || (cp .env.example .env && echo "Created .env from template")
