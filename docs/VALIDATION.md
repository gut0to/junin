# VALIDATION — evidências da `v0.1.0-rc.1`

O ambiente foi Windows 11 com Docker 29.9.2 / Compose v5.6.1, Node 22.14 local e uv 0.13.7, entre 2026-12-02 e 2026-12-03. Todos os dados usados são fictícios. Este relatório registra o que **foi executado e o resultado real**. Nada aqui afirma ausência de erros.

## Executado e aprovado
| Área | Comando | Resultado |
|---|---|---|
| API: lint/format | `uv run ruff check .` · `uv run ruff format --check .` | limpo |
| API: tipos | `uv run mypy src tests` | limpo |
| API: testes no host | `uv run pytest --cov=junin` | 135 passados, 1 pulado (backup completo precisa de pg_dump), cobertura 84% |
| API: testes **na imagem** | `sh scripts/backup-test.sh` | **136 passados, 0 pulados** (inclui backup→restore cifrado com pg_dump/pg_restore 17) |
| API: contrato OpenAPI | `create_app().openapi()` comparado a `apps/web/openapi.json` | idêntico (84 rotas) |
| Web: lint/tipos/unit | `npx eslint . --max-warnings 0` · `npx tsc --noEmit` · `npx vitest run` | limpo · limpo · 20 passados |
| Web: build | `npm run build` (e no Docker) | sucesso |
| Web: E2E | `npx playwright test` (mobile Pixel 7 390×844 + desktop 1280×800, build de produção, API e Postgres reais) | **26/26 passados** |
| Coletor WhatsApp | `npm run lint` · `typecheck` · `npm test` · `build` | limpo · limpo · 40 passados · sucesso |
| Coletor: assinatura | vetores gerados pela função Python da API | iguais (JSON e mídia) |
| Coletor × API real (`WA_MODE=web`) | script com o cliente compilado | config assinada 200. Replay → 409 `replay_detected`. Assinatura errada → 401. Token errado → 401. QR entregue só ao titular autenticado. Heartbeat atualiza o status. Ingestão: criada / duplicada / rejeitada `contact_not_allowed` / rejeitada `not_direct_chat` |
| Coletor: imagem | container com `--read-only --cap-drop ALL` | desligado → sai 0. Config inválida → sai 1 com mensagem. Chromium headless renderiza. Adaptador carrega. Usuário não-root |
| Transcritor | `uv run ruff/mypy/pytest` | limpo · limpo · 6 passados |
| Transcritor: real | container somente leitura, sem rede, modelo `tiny`, fala pt-BR sintetizada (espeak-ng) | sem token → 401; MIME errado → 415; áudio → **200 com texto**; nenhum arquivo temporário restante |
| Compose | `docker compose build` + `up -d --wait` | todos os serviços saudáveis |
| Smoke test via Caddy | curl em `http://localhost:8080` | `/health/ready` ok. `/internal/*` → 404. CSP, X-Frame-Options e HSTS presentes. Login 200. Sem CSRF → 403. Criação → 201. Integrações com status real (WhatsApp desligado, IA por regras) |
| Backup/restore operacional | `make backup` · `scripts/restore.sh` | backup cifrado + manifesto. O restore (com backup de segurança automático) removeu o dado criado depois do backup; contagens conferem |
| Caddyfile | `caddy validate` | válido |
| Segredos no histórico | `gitleaks git` com `.gitleaks.toml` | nenhum vazamento (o allowlist cobre só valores fictícios de teste) |
| Licenças | `THIRD_PARTY_LICENSES.md` gerado dos pacotes instalados | sem GPL/AGPL; LGPL apenas como biblioteca (psycopg, libvips, node-webpmux) |

## rc.3 — memória em notas (ADR-009)
| Área | Comando | Resultado |
|---|---|---|
| API completa (host) | `uv run pytest` | **156 passados**, 1 pulado (backup com pg_dump, coberto na imagem) |
| Testes de memória | `pytest tests/test_memory.py` | 8 passados: wikilinks/backlinks e deduplicação; IA anota hipótese e substitui só após confirmação (auditado, sem ChatAction); rejeitada nunca é recuperada; token MCP de leitura → 403; chat por regras anota/recupera e não confunde pergunta nem lembrete; relações, grafo e isolamento entre workspaces; vault do Obsidian (frontmatter, relações, aviso de hipótese, rejeitadas fora); exportação exige reauth |
| Migração 0003 | `alembic upgrade` → `downgrade -1` → `upgrade` → `alembic check` | ok; sem diferença entre modelos e banco |
| Web | `eslint .` · `tsc --noEmit` · `vitest run` · `next build` | limpo · limpo · **22 passados** (+2 do renderizador de memória: links e nada de HTML) · sucesso |
| Web: E2E | `npx playwright test` (mobile + desktop, build de produção, API e Postgres reais) | **28/28 passados**, incluindo memória: "lembre que…" no assistente, nova memória com `[[link]]` resolvido e pendente, backlink, grafo e nenhum estouro horizontal no mobile |
| LLM real escrevendo memórias | — | **não testado com chave real**; coberto por LLM roteirizado nos testes (ferramentas expostas, hipótese, substituição) |
| Abrir o vault no Obsidian | — | **não verificado no app Obsidian**; estrutura do zip validada em teste |

## rc.2 — busca por significado (R19, ADR-008)
| Área | Comando | Resultado |
|---|---|---|
| API completa (host) | `uv run ruff check` · `ruff format --check` · `mypy src tests` · `pytest` | limpo · limpo · limpo · **148 passados**, 1 pulado (backup com pg_dump, coberto na imagem) |
| Testes semânticos | `pytest tests/test_semantic.py` (servidor de embeddings falso local) | 13 passados: só por significado; fusão; cifragem; reindexação; consentimento; lixeira/exclusão; queda do modelo; desligar; troca de modelo; provedor externo com orçamento; validação de config; corte relativo; lock |
| Migração 0002 | `alembic upgrade` → `downgrade -1` → `upgrade` → `alembic check` | ok; sem diferença entre modelos e banco |
| Embedder | `ruff` · `mypy` · `pytest` | limpo · limpo · 6 passados |
| Embedder: modelo real | container somente leitura, `--network none`, MiniLM multilíngue | 384 dimensões. Sem token → 401. Usuário 10003. Em 9 consultas pt-BR, o primeiro resultado acertou 7 |
| Stack de ponta a ponta | `compose --profile semantic up --wait` + Caddy | indexação pelo beat (3 notas). "pagar boleto" → "Quitar a fatura do cartão"; "consulta odontológica" → "Marcar consulta no dentista"; "viajar" → "Reservar hotel e passagem", todos com `match=semantic` |
| Web | `eslint` · `tsc` · `vitest` | limpo · limpo · 20 passados |
| Web: E2E | `npx playwright test` (mobile + desktop, build de produção) | **26/26 passados** |
| Gemini (modo provider) | — | **não testado com chave real**; só com servidor falso (formato, `dimensions`, orçamento) |

Também corrigido: o E2E fazia login antes de cada teste e, com a suíte mais rápida, estourava o limite de 10 logins/min por IP, o que dependia do relógio. Agora loga uma vez por projeto e reaproveita a sessão. O limite de segurança continua o mesmo.

Falha real encontrada e corrigida: o unlock do advisory lock da indexação podia cair em outra conexão do pool e travar a indexação para sempre. Agora o lock fica numa conexão dedicada, com teste de regressão.

## Falhas encontradas e corrigidas nesta validação
- **E2E:** página de importação com 551 px no celular (`<code>` sem quebra). Corrigido, e o E2E ganhou uma guarda contra estouro horizontal em todas as telas.
- **E2E:** landmark de navegação do desktop sem nome acessível. Corrigido.
- **Transcritor:** **toda** transcrição real falhava (PyAV 19 removeu um argumento que o faster-whisper 1.2.1 usa). Fixado `av>=17,<19` e verificado com áudio.
- **Restore:** no Git Bash do Windows, o caminho `/backups` era reescrito. O script agora usa `MSYS_NO_PATHCONV=1` e, em falha, deixa os serviços parados com instruções, em vez de religar sobre um banco em estado incerto.
- **Testes de webhook** dependiam do horário (quiet hours após 22 h). Corrigido.

## NÃO executado (pendente, com motivo)
| Item | Motivo |
|---|---|
| CI no GitHub Actions | sem remoto, por regra do projeto. O workflow foi validado como YAML; os mesmos passos rodaram localmente |
| WhatsApp Web com conta real | exige autorização do titular e conta de teste (docs/04, docs/PILOTO.md). Não houve contato com servidores do WhatsApp |
| Push em iPhone/Android real | exige HTTPS público e aparelho |
| LLM com chave real e Grok Bot (MCP/webhook) | exige credenciais e conta do titular. Coberto por testes com servidores falsos locais |
| HTTPS automático com domínio real | exige domínio e DNS |
| Transcrição com o modelo `small` | testado com `tiny`, para o download caber no teste. Qualidade real a medir no piloto |
| Carga e uso prolongado | piloto de 1–2 semanas (docs/PILOTO.md) |

## Riscos conhecidos
- O coletor WhatsApp não é oficial: pode quebrar com mudanças do WhatsApp Web e a conta pode sofrer restrição (ADR-002).
- A API roda com 1 processo por causa do QR em memória (ADR-007).
- A busca em mensagens é limitada às mais recentes de contatos autorizados (ADR-004).
- O modo por regras tem recall menor que o modo com IA. A qualidade deve ser medida com o feedback da inbox.

## Git
- Branch de entrega: `feat/junin-v1`.
- Os commits seguem Conventional Commits (`git log --oneline`).
- O SHA final e a tag estão no fim do PROGRESS.md.
