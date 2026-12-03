# Junin operation shortcuts. On Windows without make, see the equivalent commands in the README.
SHELL := /bin/sh
COMPOSE ?= docker compose
# Git Bash on Windows: keep container paths such as /backups untouched.
export MSYS_NO_PATHCONV := 1

.PHONY: help install setup up down status logs create-owner seed-demo backup backups restore check e2e test-deps test-deps-down backup-test

help: ## List the commands
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk 'BEGIN{FS=":.*## "}{printf "  make %-15s %s\n", $$1, $$2}'

install: ## Everything in one go: secrets, build, start, owner account. Production: make install DOMAIN=your.domain
	sh install.sh $(DOMAIN)

setup: ## Create .env with secrets (never overwrites). Production: make setup DOMAIN=your.domain
	sh scripts/setup.sh $(DOMAIN)

up: ## Build + migrations + services (optional profiles via COMPOSE_PROFILES in .env)
	$(COMPOSE) up -d --build --wait

down: ## Stop the services (volumes and data are kept)
	$(COMPOSE) down

status: ## Service state and API readiness
	$(COMPOSE) ps
	$(COMPOSE) exec -T api python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/health/ready', timeout=5).read().decode())"

logs: ## Recent logs (no message content). SERVICE=api to filter
	$(COMPOSE) logs --tail=200 -f $(SERVICE)

create-owner: ## Create the owner (password asked in the terminal, never as an argument)
	$(COMPOSE) exec api junin create-owner

seed-demo: ## Fictitious demo data (refused in production)
	$(COMPOSE) exec api junin seed-demo --yes

backup: ## Encrypted backup + manifest/checksum in the backups volume
	$(COMPOSE) exec -T api junin backup

backups: ## List available backups
	$(COMPOSE) exec -T api ls -l /backups

restore: ## Restore a backup: make restore FILE=junin-backup-....jbk (asks for confirmation)
	sh scripts/restore.sh $(FILE)

check: ## Lint, typecheck, unit/integration tests and builds
	sh scripts/check.sh

e2e: ## End-to-end tests (Playwright) in an isolated environment
	sh scripts/e2e.sh

backup-test: ## Run the backup/restore test inside the API image (pg_dump 17)
	$(COMPOSE) -f compose.test.yml up -d --wait
	sh scripts/backup-test.sh

test-deps: ## Start only the test Postgres/Redis (127.0.0.1:55432 / 56379)
	$(COMPOSE) -f compose.test.yml up -d --wait

test-deps-down: ## Remove the test Postgres/Redis
	$(COMPOSE) -f compose.test.yml down
