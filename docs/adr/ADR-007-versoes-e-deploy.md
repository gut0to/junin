# ADR-007 — Versões, layout do repositório e deploy

- **Status:** aceito (v0.1.0-rc.1)
- **Data:** 2026-12-03

## Decisão — stack e versões (verificadas no build e nos testes)
| Camada | Versão | Observação |
|---|---|---|
| Python | 3.12 (imagem `python:3.12-slim-trixie`) | `uv` 0.13.7 com `uv.lock` |
| API | FastAPI, SQLAlchemy 2.1, Alembic, psycopg 3, Celery 5.7, Pydantic 2 | SQLAlchemy puro, **sem SQLModel**: menos uma camada, tipos explícitos com mypy |
| Banco | PostgreSQL 17.6 | `pg_dump`/`pg_restore` 17 na imagem da API (Debian trixie) |
| Fila | Redis 7.4 | só broker (ADR-001) |
| Web | Node 22.21.1, Next.js 16.5 (App Router, `output: standalone`), React 19.3, TanStack Query 5, Tailwind 4, Zod 4 | |
| Ferramentas web | TypeScript **5.9.3**, ESLint **9.39.5** | TS 6/7 e ESLint 10 ainda incompatíveis com `eslint-config-next`/`openapi-typescript`; reavaliar |
| Testes web | Vitest 5, Playwright 1.65 (jsdom 29 por compatibilidade com Node 22.14 local) | |
| Coletor | whatsapp-web.js 1.34.8 + Chromium do Debian | sem download de navegador pelo Puppeteer |
| Transcrição | faster-whisper (CPU, int8) | modelo baixado uma vez para um volume |
| Proxy | Caddy 2.10.2 | HTTPS automático com domínio |

Não se usam tags `latest`. As imagens são fixadas por versão e as dependências por lockfile. As actions de CI são fixadas por SHA.

## Decisão — UI
Componentes próprios com Tailwind (`src/components/ui.tsx`), **sem shadcn/ui**. São poucos componentes, foram revisados para acessibilidade (rótulos, foco, `role`) e evitam gerar dezenas de arquivos. Ícones `lucide-react`.

## Decisão — layout do repositório (diferenças do desenho em docs/02)
- `contracts/` na raiz, em vez de `packages/contracts/`: veio assim no pacote de contexto e é lido pela API (`junin/paths.py`).
- Fixtures em `fixtures/` (raiz) e `apps/api/tests/fixtures`. O E2E fica em `apps/web/e2e`, junto do Playwright.
- Os Dockerfiles ficam em cada app (`apps/*/Dockerfile`). Em `infra/` ficam só o Caddyfile e o SQL dos testes.
- Novo `apps/transcriber/` (serviço opcional de áudio).

## Decisão — deploy
- Docker Compose em um host com Caddy na borda, migrações como job único (`migrate`) e healthchecks.
- Serviços não-root, sem capabilities, rootfs somente leitura e limites de memória/CPU.
- **API com 1 processo uvicorn:** o QR do WhatsApp vive na memória do processo (ADR-002). A carga de um titular cabe com folga. Para escalar, mover o QR para o Redis com TTL curto (e cifrado) antes de aumentar os workers.
- O E2E local usa um build de produção (`next build` + `next start` em `.next-e2e`), contra a API real e um banco `*_e2e` recriado a cada execução.

## Alternativas consideradas
- **Kubernetes ou serviços gerenciados:** desproporcional para um titular. Rejeitado no piloto.
- **Nginx:** o Caddy foi escolhido pela automação de HTTPS (como em docs/02).

## Reversibilidade
Alta. Atualizações seguem o RUNBOOK: backup, teste de migração em cópia, deploy e rollback.
