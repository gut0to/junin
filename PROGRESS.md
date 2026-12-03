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

## Concluído (fechamento)
- Imagens dos perfis `whatsapp` e `audio` construídas e testadas (coletor e transcritor reais).
- Documentação: README, CHANGELOG, VALIDATION, RUNBOOK, ADR-001..007, THIRD_PARTY_LICENSES, PILOTO.
- Diagrama do fluxo: `docs/fluxo-junin.excalidraw`.
- Tag local `v0.1.0-rc.1` (sem push; sem remoto).

## Pendente (externo; NÃO aprovado)
- WhatsApp real em conta de teste; push em iPhone real; Grok Bot e LLM com chave real;
  CI no GitHub (sem remoto aqui); HTTPS com domínio real; piloto de 1–2 semanas.
  Detalhes em docs/VALIDATION.md e docs/PILOTO.md.

## rc.2 (2026-12-03)
- R19 completo: busca por significado (ADR-008). Modelo local pequeno por padrão (serviço `embedder`, perfil `semantic`); Gemini e outros provedores compatíveis são opcionais.
- Validação em docs/VALIDATION.md (seção rc.2): API com 148 testes, embedder com 6, web com 20, E2E 26/26 e stack de ponta a ponta com o modelo real.
- Pendentes externos: Gemini com chave real; qualidade da busca no piloto.

## rc.3 (2026-12-03)
- Memória em notas ligadas estilo Obsidian (ADR-009), inspirada no RecallVault:
  - a IA (assistente e Grok Bot) anota hipóteses e o titular confirma;
  - wikilinks, relações com tipo, grafo, histórico e exportação de vault.
- Validação em docs/VALIDATION.md (seção rc.3): API com 156 testes, web com 22, E2E 28/28.
- Apresentação: `docs/apresentacao-junin.excalidraw` (visão simples + visão técnica).
- Pendentes externos: LLM real escrevendo memórias; abrir o vault no Obsidian.

## Estado
Release candidata `v0.1.0-rc.3` pronta, com todos os requisitos P0/P1 implementados e testados internamente. A publicação (remoto, push) fica com o proprietário.
