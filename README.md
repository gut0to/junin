<div align="center">

# Junin

**A self-hosted personal assistant that turns your conversations into commitments, reminders, and a linked memory you can open in Obsidian.**

Mobile-first PWA · FastAPI + PostgreSQL · works fully **without** AI, WhatsApp, or any external service

![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-17-4169E1?logo=postgresql&logoColor=white)
![Next.js](https://img.shields.io/badge/Next.js-16-000000?logo=nextdotjs&logoColor=white)
![Docker](https://img.shields.io/badge/Docker_Compose-2496ED?logo=docker&logoColor=white)
![Release](https://img.shields.io/badge/release-v1.0.0-2ea44f)
![License](https://img.shields.io/badge/license-PolyForm_Noncommercial-blueviolet)

</div>

---

## Why

Promises get lost in chat threads: *"I'll pay the installment on Friday"*, *"send me the proposal by Monday"*, *"she only accepts PIX"*. Junin reads **only the conversations you explicitly authorize**, finds deadlines, payments, and requests, and turns them into alerts with the original message as evidence. Then it **remembers** what matters, as linked notes you control.

The interface is in Brazilian Portuguese (pt-BR). The code, APIs, and this README are in English.

## Highlights

| | |
|---|---|
| 🧠 **Linked memory, Obsidian-style** | Notes with `[[wikilinks]]`, backlinks, typed relations (*supports*, *contradicts*, *depends on*), and an interactive graph. One click exports an Obsidian vault (Markdown and YAML frontmatter). |
| ✍️ **The AI takes notes, you stay in charge** | The assistant and an external agent (Grok via MCP) can `remember` things while they work. What they write lands as a **hypothesis** in a review queue. It is used as fact only after you confirm it. Replacements keep history instead of overwriting. |
| 📲 **WhatsApp that stays connected** | Link your own number once by QR from Settings and Junin follows your direct chats (all of them, or only the ones you pick). It recovers what arrived while it was offline, never reads groups, and never sends anything. |
| ⏰ **Tasks and reminders on their own** | When a followed chat says *you* must do something by a date, Junin can create the task and a reminder for you, and move them if the date changes. Anything you edit is left alone. |
| 🔔 **Alerts with evidence, in seconds** | Payments, deadlines, requests, and meetings are detected by an optional LLM (JSON-Schema output, daily budget, circuit breaker) or by deterministic **rules** when no AI is configured. Deadlines and who must act are re-checked on the server, and every alert links back to the message that caused it. |
| 🔎 **Hybrid search** | Full-text search fused (RRF) with optional semantic search from a small **local** multilingual model on CPU. Nothing leaves the server, and the vectors are encrypted at rest. |
| 🗓️ **Everyday tools** | Tasks (checklists, recurrence), calendar, notes, projects, contacts, a reminder scheduler with quiet hours, a daily briefing, and Web Push. |
| 🤖 **Assistant with guardrails** | The chat proposes actions and executes them **only after confirmation**. Retrieved third-party text is always treated as data, never as instructions. |
| 🔐 **Privacy by design** | Per-field AES-256-GCM encryption, consent per contact, tombstoned deletion, configurable retention, audit log, encrypted backups with verified restore, CSRF, re-authentication for sensitive actions. |

## Architecture

```mermaid
flowchart LR
  subgraph Clients
    PWA["PWA<br/>(iPhone / desktop)"]
    MCPC["AI agent via MCP<br/>(read / write tokens)"]
    COL["wa-collector<br/>opt-in, read-only"]
  end
  PWA -->|HTTPS| CADDY[Caddy]
  MCPC -->|/mcp| CADDY
  CADDY --> WEB[Next.js]
  CADDY --> API
  COL -->|HMAC + nonce| API
  subgraph API["FastAPI (same services for UI, chat and MCP)"]
    ING[Ingestion + outbox]
    CHAT[Chat & tools]
    MEM[Memory notes & graph]
    SRCH[Hybrid search]
  end
  API --> PG[("PostgreSQL 17<br/>source of truth<br/>encrypted fields")]
  PG --> DISP[Dispatcher] --> REDIS[(Redis)] --> WORK[Celery workers<br/>rules or LLM]
  WORK --> PG
  BEAT[Beat: reminders,<br/>digests, indexing] --> EMB[Local embedder<br/>MiniLM, CPU]
  WORK -.optional.-> LLM[OpenAI-compatible LLM]
  MEM -.-> VAULT[Obsidian vault .zip]
```

Two Excalidraw boards live in [`docs/`](docs/). Open them at [excalidraw.com](https://excalidraw.com) (*Open*) or in the VS Code extension.
- [`apresentacao-junin.excalidraw`](docs/apresentacao-junin.excalidraw): a presentation with a simple overview and a technical deep dive, including the memory lifecycle.
- [`fluxo-junin.excalidraw`](docs/fluxo-junin.excalidraw): the end-to-end system flow.

### Design decisions worth a look
- **The transactional outbox.** A message and its processing event are committed together. A dispatcher publishes to Celery, and workers are idempotent. Redis is only a broker, never the source of truth.
- **The memory model.** It is inspired by [RecallVault](https://github.com/gut0to/RecallVault).
  - Each note records its origin: `user`, `assistant`, `mcp`, or `rules`.
  - What the AI writes is `inferred` until the owner confirms it. `rejected` notes are never recalled or exported. `supersedes_id` retires an old note on confirmation, without deleting it.
  - Wikilinks are resolved at read time, and a dangling link is shown as *not written yet*.
- **No vendor lock-in for AI.** Rules mode is complete on its own. The LLM, the semantic search provider, and the AI agent are all optional, and their real status is shown in Settings.
  - I benchmarked local embedding models on 20 pt-BR queries. MiniLM, mpnet, and e5-large all scored 16/20 top-1. The small model is 4× to 18× faster, so it is the default.
- **Honest capabilities.** There is no fake data in production, and fixture mode is refused when `APP_ENV=production`. The API also refuses to boot with weak secrets or a non-HTTPS URL.

## Services

| Service | Role |
|---|---|
| `caddy` | The only exposed port. Automatic HTTPS. Blocks `/internal`. |
| `web` | Next.js PWA: Today, Inbox, Tasks, Calendar, Notes, **Memory**, Contacts, Projects, Search, Assistant, Settings. |
| `api` | FastAPI: auth, data, ingestion, analysis, chat, MCP server. |
| `migrate` | Alembic migrations before the API starts. |
| `worker` · `beat` · `dispatcher` | Durable queue, reminders, digests, notifications, retention, semantic indexing. |
| `postgres` · `redis` | Database and broker, on the internal network only. |
| `embedder` *(profile `semantic`)* | Local multilingual embeddings (fastembed / ONNX, offline). |
| `transcriber` *(profile `audio`)* | Local audio transcription (faster-whisper, offline). |
| `wa-collector` | **Unofficial, opt-in.** Idle until you click *Conectar WhatsApp* in Settings. Read-only, direct chats only (groups dropped), restarts itself on browser errors and backfills what it missed. It may violate WhatsApp's terms, so use your own account at your own risk; importing exported chats is the alternative. |

## Quick start

Requirements: Docker with Compose v2 (on Windows, Docker Desktop running).

**One command.** It writes `.env` with strong random secrets, builds and starts everything, asks you to create your login, and opens the browser. Running it again is safe.

```bash
sh install.sh                      # Linux / macOS (or: make install)
```

```powershell
powershell -ExecutionPolicy Bypass -File install.ps1   # Windows, or double-click install.cmd
```

Then, inside the app, go to **Ajustes › Integrações** (Settings › Integrations):

1. **Conectar WhatsApp**: read the QR with your phone, then pick the chats to follow.
2. **Inteligência artificial** *(optional)*: choose Gemini, Grok, OpenAI or any OpenAI-compatible API, paste the key, click *Testar conexão*. Without a key, Junin uses its rules engine.
3. **Automação**: turn automatic tasks and reminders, MCP and semantic search on or off.

For a real domain, run `sh install.sh your.domain`. Caddy fetches the certificate automatically. `make seed-demo` adds fictitious demo data (non-production only).

<details>
<summary>Step by step instead</summary>

```bash
make setup          # writes .env with strong random secrets (never overwrites)
make up             # build, migrate, start, wait until healthy
make create-owner   # create the single owner account
```

</details>

> Keep `DATA_ENCRYPTION_KEY` and `BACKUP_ENCRYPTION_KEY` **off the server**. Without them, the encrypted data and the backups cannot be read.

### Optional integrations (all off by default)

WhatsApp, AI provider and key, MCP, semantic search and automatic actions are switched **from the Settings screen**; the server keeps those choices in the database (the key encrypted) and they win over `.env`. The variables below are the defaults, for unattended deploys.

| Feature | Enable with |
|---|---|
| LLM analysis and chat | Settings screen, or `AI_MODE=provider`, `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY`, `LLM_ALLOWED_HOSTS` (any OpenAI-compatible API) |
| Semantic search (local) | `COMPOSE_PROFILES=semantic`, `EMBEDDINGS_MODE=local`, `EMBEDDINGS_URL=http://embedder:8020/v1` |
| AI agent via MCP | Settings screen or `MCP_ENABLED=true`, then create a read or write token in Settings. Memory tools: `recall_memories`, `memory_graph`, `remember`, `link_memories` |
| Web Push | HTTPS, plus `junin gen-vapid` and `WEB_PUSH_ENABLED=true` |
| Audio transcription | `COMPOSE_PROFILES=audio`, `WA_AUDIO_ENABLED=true` |

See [`.env.example`](.env.example) for every setting.

## Development

```bash
make test-deps                           # Postgres/Redis for tests on 127.0.0.1:55432/56379
cd apps/api && uv sync && uv run pytest  # API
cd apps/web && npm ci && npm test        # web unit tests
make check                               # lint, types, tests and builds for every app
sh scripts/e2e.sh                         # Playwright (mobile + desktop) against the real API
```

```
apps/api           FastAPI, SQLAlchemy 2, Alembic, Celery
apps/web           Next.js PWA, TanStack Query, Tailwind, Playwright
apps/embedder      local embeddings service (OpenAI-compatible /v1/embeddings)
apps/transcriber   local speech-to-text service
apps/wa-collector  opt-in WhatsApp collector (TypeScript)
contracts/         JSON Schemas for envelopes, analysis and webhooks
prompts/           versioned LLM prompts
fixtures/          fictitious test data only
infra/ scripts/    Caddy, test init, setup/backup/restore/check scripts
```

### Quality gates

ruff, mypy (strict), ESLint (zero warnings), and `tsc` run across all apps, and CI runs them on every push. At v1.0.0:
- **API:** 215 tests against a real PostgreSQL database, including the classifier pipeline, the outbox, privacy and backup/restore.
- **Web:** 22 unit tests, plus 30 Playwright E2E tests on mobile and desktop against a production build and a real API, including a guard against horizontal overflow on mobile.
- **Other services:** 44 collector tests, 6 transcriber tests and 6 embedder tests.
- **Security:** secrets are scanned with gitleaks.

Validated end to end with a real WhatsApp account and a live Gemini key. Web Push on an iPhone and a deploy behind a public domain are supported but have not been exercised outside a local install yet.

## License

Junin is **source-available, not open source**. It is released under the [PolyForm Noncommercial License 1.0.0](LICENSE.md).

- ✅ **Allowed:** read the code, fork it, modify it, and run it for personal use, study, research, hobby projects, or noncommercial organizations. You can also share your fork under the same terms, keeping the `Required Notice` line.
- ❌ **Needs permission:** commercial use, such as selling it, offering it as a paid service, or using it inside a for-profit product. Open an issue or reach out via [GitHub](https://github.com/gut0to) to talk about a commercial license.

Third-party components keep their own licenses, listed in [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md).

## Contributing

Issues and pull requests are welcome. Contributions are accepted under the same license terms. Please use only fictitious data in tests and fixtures, never real conversations.
