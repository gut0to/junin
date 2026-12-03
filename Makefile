# Junin — atalhos de operação. No Windows sem make, veja os comandos equivalentes no README.
SHELL := /bin/sh
COMPOSE ?= docker compose
# Git Bash on Windows: keep container paths such as /backups untouched.
export MSYS_NO_PATHCONV := 1

.PHONY: help setup up down status logs create-owner seed-demo backup backups restore check e2e test-deps test-deps-down backup-test

help: ## Lista os comandos
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk 'BEGIN{FS=":.*## "}{printf "  make %-15s %s\n", $$1, $$2}'

setup: ## Gera .env com segredos (não sobrescreve). Produção: make setup DOMAIN=seu.dominio
	sh scripts/setup.sh $(DOMAIN)

up: ## Build + migrações + serviços (perfis opcionais via COMPOSE_PROFILES no .env)
	$(COMPOSE) up -d --build --wait

down: ## Para os serviços (volumes e dados são preservados)
	$(COMPOSE) down

status: ## Estado dos serviços e prontidão da API
	$(COMPOSE) ps
	$(COMPOSE) exec -T api python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/health/ready', timeout=5).read().decode())"

logs: ## Logs recentes (sem conteúdo de mensagens). SERVICE=api para filtrar
	$(COMPOSE) logs --tail=200 -f $(SERVICE)

create-owner: ## Cria o titular (senha pedida no terminal, nunca em argumento)
	$(COMPOSE) exec api junin create-owner

seed-demo: ## Dados fictícios de demonstração (recusado em produção)
	$(COMPOSE) exec api junin seed-demo --yes

backup: ## Backup cifrado + manifesto/checksum no volume de backups
	$(COMPOSE) exec -T api junin backup

backups: ## Lista os backups disponíveis
	$(COMPOSE) exec -T api ls -l /backups

restore: ## Restaura um backup: make restore FILE=junin-backup-....jbk (pede confirmação)
	sh scripts/restore.sh $(FILE)

check: ## Lint, typecheck, testes unitários/integração e builds
	sh scripts/check.sh

e2e: ## Testes ponta a ponta (Playwright) em ambiente isolado
	sh scripts/e2e.sh

backup-test: ## Roda o teste de backup/restore dentro da imagem da API (pg_dump 17)
	$(COMPOSE) -f compose.test.yml up -d --wait
	sh scripts/backup-test.sh

test-deps: ## Sobe apenas Postgres/Redis de teste (127.0.0.1:55432 / 56379)
	$(COMPOSE) -f compose.test.yml up -d --wait

test-deps-down: ## Remove Postgres/Redis de teste
	$(COMPOSE) -f compose.test.yml down
