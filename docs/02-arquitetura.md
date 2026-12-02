# 02 — Arquitetura

## Escolha
Monólito modular FastAPI + workers, frontend Next.js, adaptador WhatsApp Node separado. Evitar microserviços desnecessários. PostgreSQL como fonte de verdade; Redis para broker/cache não durável; fila transacional outbox e reconciliação garantem recuperação. Grok Bot é integração, não banco nem scheduler crítico. Um único usuário no piloto, estrutura workspace pronta para isolamento, sem cadastro público.

```mermaid
flowchart TD
  W[WhatsApp Web autorizado e opcional] --> C[Coletor Node isolado]
  I[Importação autorizada] --> A[FastAPI ingestão]
  C -->|HTTP autenticado| A
  A --> P[(PostgreSQL)]
  P --> O[Outbox dispatcher]
  O --> Q[Redis broker]
  Q --> J[Workers Celery]
  J --> L[Classificador LLM ou regras]
  J --> P
  S[Celery beat e reconciliador] --> J
  P --> N[Notificações e alertas]
  N --> U[PWA Junin]
  N --> G[Grok webhook opcional]
  U --> A
  B[Grok Bot] --> M[MCP autenticado]
  M --> A
```

## Stack
Python 3.12+ com FastAPI, SQLModel/SQLAlchemy 2, Pydantic v2, Alembic, psycopg, Celery, pytest, Ruff, mypy; Node LTS compatível, TypeScript, Next.js App Router, React, Tailwind, shadcn/ui, TanStack Query, Zod, Vitest, Playwright; PostgreSQL estável + extensão pgvector opcional; Redis; Docker Compose; Nginx ou Caddy (escolher Caddy pela automação HTTPS quando houver domínio). Cliente WhatsApp Web.js em serviço opt-in, Chromium/Puppeteer; persistência de sessão em volume privado, sem acesso por outros serviços. Faster-Whisper CPU como perfil opcional, com modelos baixados explicitamente e limites de mídia. Pin versões e imagens compatíveis no lockfile e manifesto; não usar `latest` em produção.

## Repositório desejado
```text
junin/
  CLAUDE.md
  README.md / CHANGELOG.md / PROGRESS.md
  docs/ (contexto, ADRs, VALIDATION.md, RUNBOOK.md)
  apps/web/ (Next.js)
  apps/api/ (FastAPI, migrations, domínio, adapters, tasks)
  apps/wa-collector/ (Node/TS, adaptador opt-in)
  packages/contracts/ (JSON Schema e tipos gerados)
  prompts/ (prompts versionados)
  tests/fixtures/ e tests/e2e/
  infra/ (Caddyfile, dockerfiles, config)
  scripts/ (setup, checks, seed-demo, backup, restore)
  .github/workflows/ci.yml
  compose.yml / .env.example / .gitignore / Makefile
```

Módulos backend: auth/workspaces, contacts, messages, imports, projects, notes, tasks, calendar, reminders, intelligence, alerts, notifications, audit, mcp, integrations, admin/health. Usar services/repositories com transações explícitas; API não contém regras duplicadas e MCP reutiliza os mesmos services. Worker não invoca REST interno para operações que podem usar services com contexto de workspace explícito.

## Pipeline durável
1. Filtro de elegibilidade no coletor, antes de texto/mídia chegar ao backend. Backend refaz checagem e rejeita tipo desconhecido.
2. Validação de envelope, assinatura, tamanho, timezone, contato e idempotência. Inserir mensagem + outbox na mesma transação. Responder sucesso somente após commit.
3. Dispatcher publica ID do evento; se Redis cai, mantém outbox pendente. Publicação duplicada é esperada. Worker obtém lease por job, processa idempotentemente e registra resultado. Reconciliação republica trabalho pendente/lease expirada. Não usar garantia fictícia de exactly-once.
4. Agrupar mensagens de conversa em janela de 30–90s configurável, com limite de espera 120s; caso de prazo imediato pode ir por fast path. Ordenar por occurred_at e id, não chegada. Reprocessar apenas janela afetada por atraso, não apagar ajustes manuais.
5. Recuperar contexto permitido; classificar e validar saída; reconciliar assunto/obrigação; inserir alerta/tarefa sugerida e eventos de notificação em transação única. UI consulta status e eventos por polling incremental (SSE opcional).
6. Scheduler periódico busca lembretes vencidos, resumos e follow-ups usando lock/lease no banco. Ocorrências têm chaves únicas; reinício deve recuperar atrasos com política de grace period. Usar UTC e IANA timezone para calcular recorrência local.
7. Worker de delivery registra tentativas, retry exponencial com jitter, rate limit e dead-letter, separadamente para cada canal. Push e webhook falham independentemente. Não duplicar notificações por retries previsíveis; provedor pode entregar mais de uma vez, cliente deduplica quando possível.

## Modos
`APP_ENV=development|test|production`; `WA_MODE=disabled|import|web`; `AI_MODE=rules|provider`; fixtures apenas em dev/test via script explicitamente executado. Produção sem credenciais usa regras conservadoras e status degradado. Sem provider semântico, busca textual continua. Webhook e push são opcionais, inbox e scheduler sempre funcionam. Não expor Postgres, Redis, coletor, QR ou dashboards administrativos à internet.

## ADRs mínimos
- ADR-001 fonte de verdade/outbox; ADR-002 integração WhatsApp e riscos; ADR-003 agenda interna e migração; ADR-004 modelo de segurança e retenção; ADR-005 provedor IA e custos; ADR-006 Grok Bot capability/fallback; ADR-007 versões e deploy. Registrar alternativas, motivação e reversibilidade.
