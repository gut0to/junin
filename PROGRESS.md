# PROGRESS — checkpoint (2026-12-02)

## Concluído e verificado
- Backend (apps/api): FastAPI, modelos, migração Alembic 0001, auth/CSRF, CRUD, ingestão + outbox, análise por regras/LLM, scheduler, notificações (in-app, Web Push, webhook Grok), MCP, chat, importação, busca, privacidade, backup, CLI e seed.
- Verificação: `uv run pytest --cov=junin` deu 135 passados e 1 skip justificado (backup completo precisa de pg_dump). A cobertura total é 84%. `ruff check`, `ruff format --check` e `mypy` (75 arquivos) estão limpos.
- Commits do backend estão no branch `feat/junin-v1` (sem push).

## Em andamento (NÃO verificado)
- Frontend (apps/web, Next 16): as telas estão escritas (login, onboarding, Hoje, Inbox, Tarefas, Agenda, Notas, Contatos, Projetos, Busca, Assistente, Notificações, Ajustes, Importar), além do cliente de API, CSRF e reautenticação.
- Ainda NÃO foram executados: `npm run lint`, `npm run typecheck` e `npm run build`. Provavelmente há erros de tipo a corrigir.

## Pendente
1. Web:
   - Criar `public/manifest.webmanifest`, `public/sw.js` e os ícones: `icon.svg`, 192, 512, maskable e `apple-touch-icon.png`.
   - Rodar lint, typecheck e build e corrigir o que falhar.
   - Escrever os testes Vitest e Playwright (390x844 e desktop).
2. apps/wa-collector (Node + whatsapp-web.js, opt-in, HMAC, spool cifrado) e apps/transcriber (FastAPI + faster-whisper).
3. Infra:
   - compose.yml, Dockerfiles, Caddyfile e .env.example.
   - Makefile e scripts PowerShell.
   - CI (.github/workflows/ci.yml).
   - Teste de backup/restore no container.
   - Observação: o QR do WhatsApp fica em memória, então a API deve rodar com 1 worker (registrar em ADR).
4. Docs:
   - README, CHANGELOG, docs/VALIDATION.md, docs/RUNBOOK.md, ADR-001..007.
   - Licenças de terceiros e instruções para iPhone e desktop.
5. Excalidraw do fluxo em docs/fluxo-junin.excalidraw.
6. Gate final: tag v0.1.0-rc.1 só depois que tudo acima estiver verde.
