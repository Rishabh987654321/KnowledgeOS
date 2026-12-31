.DEFAULT_GOAL := help
.PHONY: hosted-roles hosted-migrate help setup services migrate dev dev-traces api-types lint format types ask eval eval-answers eval-experiments eval-injection load backup restore messages audit test test-py test-web test-e2e build check cf-build

PY := .venv/bin
WEB := npm --prefix apps/web

help: ## Show this list
	@grep -E '^[a-z0-9-]+:.*##' $(MAKEFILE_LIST) | sed -E 's/:.*## /\t/' | expand -t 12

setup: ## Install everything and create .env
	uv sync --locked
	$(PY)/python scripts/setup_env.py
	$(PY)/python scripts/setup_tokenizer.py
	$(WEB) ci
	cd apps/web && npx playwright install chromium

services: ## Start PostgreSQL and file storage, and wait until they are ready
	docker compose up -d --wait
	$(PY)/python scripts/setup_storage.py

migrate: services ## Apply migrations
	$(PY)/alembic -c apps/api/alembic.ini upgrade head

dev: migrate ## Start database, API, worker and web
	./scripts/dev.sh

dev-traces: migrate ## Like dev, and shows where the time goes at http://localhost:16686
	docker compose --profile traces up -d traces
	TRACES_URL=http://localhost:4318 ./scripts/dev.sh

lint: ## Ruff and ESLint
	$(PY)/ruff check .
	$(PY)/ruff format --check .
	$(WEB) run lint

format: ## Fix Python formatting and import order
	$(PY)/ruff check --fix .
	$(PY)/ruff format .

api-types: ## Regenerate the web app's types from the API
	$(PY)/python scripts/export_openapi.py > apps/web/openapi.tmp.json
	cd apps/web && npx openapi-typescript openapi.tmp.json -o lib/api/schema.d.ts && rm openapi.tmp.json

types: ## mypy, tsc, and that the web app's API types are current
	$(PY)/mypy
	$(PY)/python scripts/export_openapi.py > apps/web/openapi.tmp.json
	cd apps/web && npx openapi-typescript openapi.tmp.json -o lib/api/schema.d.ts --check && rm openapi.tmp.json
	$(WEB) run types

export Q EMAIL ORG
ask: ## Ask about your documents, for example: make ask Q="How much leave do I get?"
	@$(PY)/python scripts/ask.py

eval: services ## Measure search quality with the real models (not while tests run)
	$(PY)/python tests/evaluation/run.py

eval-answers: services ## Measure answers too. Uses all of Groq's daily requests and takes about a day
	$(PY)/python tests/evaluation/run.py --answers --patient

eval-experiments: services ## Compare other ways to search on the same questions
	$(PY)/python tests/evaluation/experiments.py

eval-injection: services ## Documents that try to take over the model. Uses about 15 Groq requests
	$(PY)/python tests/evaluation/injection.py

load: services ## Many people at once, with made-up models. Uses the test database
	$(PY)/python tests/load/run.py

backup: services ## Save the database and all documents in backups/. Keep it private
	$(PY)/python scripts/backup.py create

restore: services ## Into a new database and bucket: make restore FROM=backups/... DATABASE=... BUCKET=...
	$(PY)/python scripts/backup.py restore "$(FROM)" --database "$(DATABASE)" --bucket "$(BUCKET)"

hosted-roles: services ## Once: create the restricted logins on the hosted database
	$(PY)/python scripts/hosted_db.py roles

hosted-migrate: ## Update the hosted database, before deploying code that needs it
	$(PY)/python scripts/hosted_db.py migrate

messages: services ## Read messages from the contact form. DELETE=<id> removes one
	@$(PY)/python scripts/messages.py $(if $(DELETE),--delete $(DELETE))

audit: ## Known vulnerabilities and licences of every package. Asks osv.dev
	$(PY)/python scripts/audit.py

test: test-py test-web ## Python and web unit tests

test-py: services
	$(PY)/pytest

test-web:
	$(WEB) test

test-e2e: services ## Browser tests with their own servers and test database
	$(WEB) run test:e2e

build: ## Production build of the web app
	$(WEB) run build

cf-build: ## Build the web app for Cloudflare Workers
	$(WEB) run cf:build

check: lint types test ## Everything needed before a task is done
