# PROGRESS — checkpoint (2026-12-03)

Branch de entrega: `feat/junin-v1` (local, sem remoto e sem push).

## Concluído e verificado
- **API** (apps/api):
  - Componentes: FastAPI, Alembic 0001, auth/CSRF/reauth, CRUD, ingestão + outbox, análise por regras/LLM, scheduler, notificações, MCP, chat, importação, busca, privacidade, backup/restore, CLI e seed.
  - Testes: 136 passados e 0 skips dentro da imagem da API (`scripts/backup-test.sh`), incluindo o ciclo completo de backup/restore cifrado com pg_dump 17.
  - ruff e mypy limpos.
- **Web** (apps/web, Next 16 PWA):
  - Lint (0 avisos), typecheck, 20 testes Vitest e build de produção passam.
  - Playwright: 26/26 (13 no mobile Pixel 7 e 13 no desktop), contra API e Postgres reais em banco `*_e2e`. Inclui uma guarda contra estouro horizontal no mobile.
- **Transcritor** (apps/transcriber):
  - FastAPI + faster-whisper; o modelo é baixado uma vez e depois roda offline.
  - 6 testes passam; ruff e mypy limpos.
- **Coletor WhatsApp** (apps/wa-collector):
  - Opt-in, somente leitura, assinado com HMAC e nonce, com spool cifrado e falha fechada.
  - 40 testes passam; lint, typecheck e build limpos.
  - Contrato validado contra a API real: config assinada, rejeição de replay e assinatura falsa, entrega do QR, heartbeat e deduplicação/rejeições na ingestão.
- **Infra**:
  - Compose: Caddy, web, api (1 worker), migrate, postgres, redis, worker, beat e dispatcher, mais os perfis opcionais `whatsapp` e `audio`.
  - Dockerfiles não-root; Caddyfile validado.
  - `.env.example`; `scripts/setup.sh|ps1`, `restore.sh|ps1`, `check.sh`, `e2e.sh` e `backup-test.sh`; Makefile; CI com actions pinadas por SHA; `.gitleaks.toml`.
- **Stack real**:
  - `docker compose up -d --wait` deixou tudo saudável. Smoke test pelo Caddy: health OK, `/internal` bloqueado, CSP/HSTS presentes, login, CSRF e criação de dados OK.
  - Backup feito e restore via `scripts/restore.sh` verificado: o dado criado depois do backup sumiu e as contagens conferem.

## Em andamento
- Build das imagens dos perfis `whatsapp` e `audio`.
- Documentação:
  - README, CHANGELOG, VALIDATION, RUNBOOK, ADRs, licenças de terceiros, checklist do piloto, instruções para iPhone e desktop, e publicação manual.
- Excalidraw do fluxo em `docs/fluxo-junin.excalidraw`.

## Pendente
- Gate final: rodar check completo, git limpo e tag `v0.1.0-rc.1`.
- Validações externas ficam como PENDENTES (não aprovadas):
  - WhatsApp real em conta de teste;
  - push em iPhone real;
  - Grok Bot e LLM com chave real;
  - CI no GitHub (sem remoto aqui);
  - HTTPS com domínio real.
