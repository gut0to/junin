# Junin

Assistente pessoal que transforma conversas autorizadas em pendências, alertas, tarefas e agenda. É um PWA mobile-first em pt-BR, com backend próprio. Funciona **sem IA, sem WhatsApp e sem Grok**: tudo isso é opcional.

> **Status: `v0.1.0-rc.1`.**
> - Os testes internos estão verdes ([docs/VALIDATION.md](docs/VALIDATION.md)).
> - Integrações externas reais **ainda não foram validadas**: WhatsApp em conta real, push no iPhone, Grok Bot, chave de LLM e HTTPS com domínio.
> - O que foi e o que não foi testado está listado na VALIDATION, sem promessa de ausência de erros.

- Fluxo do sistema: [docs/fluxo-junin.excalidraw](docs/fluxo-junin.excalidraw). Abra em https://excalidraw.com (menu › Abrir) ou na extensão Excalidraw do VS Code.
- Apresentação (visão simples + visão técnica, com o ciclo da memória): [docs/apresentacao-junin.excalidraw](docs/apresentacao-junin.excalidraw).
- Arquitetura e decisões: [docs/02-arquitetura.md](docs/02-arquitetura.md) e [docs/adr/](docs/adr/).
- Operação e incidentes: [docs/RUNBOOK.md](docs/RUNBOOK.md). Piloto: [docs/PILOTO.md](docs/PILOTO.md).

## Componentes
| Serviço | O que faz |
|---|---|
| `caddy` | Única porta exposta. HTTPS automático com domínio; bloqueia `/internal`. |
| `web` | PWA Next.js: Hoje, Inbox, Tarefas, Agenda, Notas, Contatos, Projetos, Busca, Assistente, Ajustes. |
| `api` | FastAPI: autenticação, dados, ingestão, análise, MCP. Roda com 1 processo (ADR-007). |
| `migrate` | Aplica as migrações Alembic antes da API subir. |
| `worker`, `beat`, `dispatcher` | Fila durável (outbox), lembretes, resumos, notificações e retenção. |
| `postgres`, `redis` | Banco (fonte de verdade) e broker, ambos em rede interna. |
| `wa-collector` *(perfil `whatsapp`)* | Coletor experimental e não oficial, só leitura, opt-in (ADR-002). |
| `transcriber` *(perfil `audio`)* | Transcrição local de áudios autorizados (faster-whisper, offline). |
| `embedder` *(perfil `semantic`)* | Busca por significado com modelo local pequeno (fastembed, offline; ADR-008). |

## Pré-requisitos
- Docker Engine 24+ com Docker Compose v2 (no Windows ou macOS, Docker Desktop).
- Para rodar com HTTPS na internet: um domínio apontando para o servidor e as portas 80/443 liberadas.
- Para desenvolver: [uv](https://docs.astral.sh/uv/) 0.13+ e Node 22. `make` é opcional; no Windows há equivalentes em PowerShell.
- Recursos: 2 vCPU e 4 GB de RAM bastam para o núcleo. Chromium (coletor) e transcrição pedem mais (veja [docs/PILOTO.md](docs/PILOTO.md)).

## Começar (uso local)
Linux/macOS:
```bash
make setup          # cria .env com segredos fortes (nunca sobrescreve)
make up             # build, migrações e serviços (espera ficar saudável)
make create-owner   # cria o titular (senha pedida no terminal)
```
Windows (PowerShell):
```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
docker compose up -d --build --wait
docker compose exec api junin create-owner
```
Abra http://localhost:8080 e entre com o titular. O onboarding pede o consentimento e mostra a situação de cada integração.

Para ver o app com dados fictícios (só fora de produção): `make seed-demo` ou `docker compose exec api junin seed-demo --yes`.

> Guarde `DATA_ENCRYPTION_KEY` e `BACKUP_ENCRYPTION_KEY` do `.env` **fora do servidor**. Sem elas, os dados cifrados e os backups não podem ser lidos.

## Produção / piloto com domínio
```bash
make setup DOMAIN=junin.seudominio.com.br    # ou: scripts\setup.ps1 -Domain junin.seudominio.com.br
make up
make create-owner
```
O setup coloca `APP_ENV=production`, `APP_BASE_URL=https://…` e publica as portas 80/443. O Caddy obtém o certificado sozinho. A API se recusa a subir em produção com segredos fracos, URL sem HTTPS ou modo fixture.

## O que funciona sem nenhuma integração
Tarefas (listas, checklist, recorrência), agenda interna, notas, projetos, contatos, busca, importação de CSV (migração do Mindlist) e de conversas exportadas do WhatsApp. Também a inbox de alertas por **regras** (sem IA), resumos e lembretes no app, além do assistente com confirmação antes de qualquer ação. O status de cada integração aparece em **Ajustes › Integrações**.

## Memória (estilo Obsidian)
Em **Memória**, o Junin guarda notas ligadas: título, texto com `[[links]]` para outras memórias, tipo (fato, decisão, preferência, lição, pessoa, compromisso), tags e relações com tipo (apoia, contradiz, depende de, relacionada a). Há backlinks, histórico de substituições e um grafo.
- **Você escreve:** pelo botão "Nova memória" ou no assistente: `lembre que a Ana prefere reuniões de manhã`. Pergunte `o que você sabe sobre Ana?`.
- **A IA escreve:** com LLM ligado, o assistente anota sozinho o que aprende. O Grok Bot anota pelo MCP com um token de escrita. Isso entra como **hipótese** em "A revisar" e só vale depois que você confirmar.
- **Obsidian:** "Exportar para Obsidian" gera um zip com um vault (`Junin/Memórias/*.md` com frontmatter e `[[links]]`). Descompacte e abra a pasta no Obsidian. Veja o [ADR-009](docs/adr/ADR-009-memoria-em-notas.md).

## Integrações opcionais
Todas ficam desligadas até você ligar. Depois de editar o `.env`, rode `make up` (ou `docker compose up -d --wait`).

| Integração | Como ligar |
|---|---|
| **IA (LLM)** | `AI_MODE=provider`, `LLM_BASE_URL` (HTTPS), `LLM_MODEL`, `LLM_API_KEY`, `LLM_ALLOWED_HOSTS` e limites `AI_*`. Sem chave, o sistema continua usando regras. Gemini via endpoint compatível: `LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai` e `LLM_ALLOWED_HOSTS=generativelanguage.googleapis.com` (não testado com chave real; mesmo alerta de privacidade do plano gratuito). |
| **Importar conversas do WhatsApp** | `WA_MODE=import`. No celular, exporte a conversa ("sem mídia") e envie em **Ajustes › Importar**. Só contatos autorizados são analisados. |
| **Coletor WhatsApp Web** (experimental) | Leia o [ADR-002](docs/adr/ADR-002-integracao-whatsapp-e-riscos.md): não é oficial, pode violar os termos e a conta pode ser restringida. Use conta de teste. Configure `WA_MODE=web` e `COMPOSE_PROFILES=whatsapp`, rode `make up` e depois, em **Ajustes › Integrações**, confirme os riscos e leia o QR no celular. Autorize contato por contato. |
| **Áudio** | Adicione `audio` em `COMPOSE_PROFILES`, `TRANSCRIBER_URL=http://transcriber:8010` e `WA_AUDIO_ENABLED=true`, e dê opt-in por contato. O modelo (`WHISPER_MODEL`, padrão `small`) é baixado uma vez. |
| **Busca por significado** | **Local (recomendado, grátis, nada sai do servidor):** adicione `semantic` em `COMPOSE_PROFILES`, `EMBEDDINGS_MODE=local`, `EMBEDDINGS_URL=http://embedder:8020/v1` e `EMBEDDINGS_MODEL=sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` (para o modelo maior, ponha `…mpnet-base-v2` nas duas variáveis `EMBEDDINGS_LOCAL_MODEL` e `EMBEDDINGS_MODEL`; ganho pequeno, 4× mais lento, veja ADR-008). **Gemini (externo):** `EMBEDDINGS_MODE=provider`, `EMBEDDINGS_URL=https://generativelanguage.googleapis.com/v1beta/openai`, `EMBEDDINGS_MODEL=gemini-embedding-001`, `EMBEDDINGS_DIMENSIONS=768` e `EMBEDDINGS_API_KEY`. Atenção: no plano gratuito do Gemini o conteúdo enviado pode ser usado pelo Google (confira os termos). Veja ADR-008. |
| **Notificações push** | Exige HTTPS. Gere as chaves com `docker compose run --rm api junin gen-vapid`, preencha `VAPID_*`, `VAPID_SUBJECT=mailto:…` e `WEB_PUSH_ENABLED=true`, e ative em **Ajustes › Notificações**. |
| **Grok Bot (MCP)** | `MCP_ENABLED=true`. Em **Ajustes › Integrações**, gere um token (leitura ou escrita) e cadastre no Grok Bot a URL `https://SEU-DOMINIO/mcp` com `Authorization: Bearer <token>`. Ferramentas de memória: `recall_memories` e `memory_graph` (leitura), `remember` e `link_memories` (exigem token de escrita; criam hipóteses). Webhook de rotina: `GROK_WEBHOOK_*` (envia só IDs). |

## Usar no iPhone e no computador
**iPhone/iPad (iOS 16.4+)**
1. Abra `https://SEU-DOMINIO` no **Safari**.
2. Toque em Compartilhar › **Adicionar à Tela de Início**.
3. Abra o Junin pelo ícone. No iOS, notificações só funcionam com o app instalado assim.
4. Em **Ajustes › Notificações**, toque em ativar e permita.

Sem HTTPS (uso local por IP), o app funciona, mas sem push.

**Android:** no Chrome, menu › **Instalar app**.

**Computador:** no Chrome ou Edge, ícone de instalar na barra de endereço (ou use como site). No Safari do macOS, Arquivo › Adicionar ao Dock.

O app mostra um aviso honesto quando está offline e não salva nada até a conexão voltar.

## Comandos
| Ação | Make | Equivalente (Windows/sem make) |
|---|---|---|
| Gerar `.env` | `make setup [DOMAIN=…]` | `scripts\setup.ps1 [-Domain …]` |
| Subir/atualizar | `make up` | `docker compose up -d --build --wait` |
| Estado | `make status` | `docker compose ps` |
| Logs (sem conteúdo privado) | `make logs [SERVICE=api]` | `docker compose logs --tail=200 -f api` |
| Criar titular | `make create-owner` | `docker compose exec api junin create-owner` |
| Redefinir senha | — | `docker compose exec api junin reset-password --email …` |
| Dados fictícios | `make seed-demo` | `docker compose exec api junin seed-demo --yes` |
| Backup cifrado | `make backup` | `docker compose exec -T api junin backup` |
| Listar backups | `make backups` | `docker compose exec -T api ls -l /backups` |
| Copiar backup para fora | — | `docker compose cp api:/backups/<arquivo> .` (copie também o `.manifest.json`) |
| Restaurar | `make restore FILE=…` | `scripts\restore.ps1 <arquivo>` |
| Parar (dados preservados) | `make down` | `docker compose down` |
| Verificações | `make check` | `sh scripts/check.sh` (Git Bash) |
| E2E | `make e2e` | `sh scripts/e2e.sh` |

## Portas e URLs
- App: `http://localhost:8080` (local) ou `https://SEU-DOMINIO`.
- API: mesma origem, em `/api/v1`. Saúde em `/health/live` e `/health/ready`. MCP em `/mcp`.
- A documentação interativa da API (`/api/docs`) só existe fora de produção. O contrato OpenAPI fica em [apps/web/openapi.json](apps/web/openapi.json).
- Postgres, Redis, coletor e transcritor **não** têm porta publicada.

## Desenvolvimento
```bash
make test-deps                           # Postgres/Redis de teste em 127.0.0.1:55432/56379
cd apps/api && uv sync && uv run pytest  # API
cd apps/web && npm ci && npm test        # Web (unit)
make check                               # tudo: lint, tipos, testes e builds
make e2e                                 # Playwright (mobile + desktop) contra API real
make backup-test                         # suíte da API dentro da imagem (backup/restore com pg_dump 17)
```
Rodar a interface contra uma API local: `JUNIN_DEV_API_ORIGIN=http://127.0.0.1:8000 npm run dev` em `apps/web`, com `uv run junin serve` em `apps/api` (variáveis como em `.env.example`, `APP_ENV=development`).

Estrutura:
- `apps/api` (FastAPI, migrações em `migrations/`);
- `apps/web` (Next.js, E2E em `e2e/`);
- `apps/wa-collector`;
- `apps/transcriber`;
- `contracts/` (JSON Schema);
- `prompts/`;
- `fixtures/` (dados fictícios);
- `infra/`;
- `scripts/`;
- `docs/`.

## Problemas comuns
- **`POSTGRES_PASSWORD` obrigatório:** falta `.env`. Rode `make setup`.
- **A API não sobe em produção:** veja `docker compose logs api`. A mensagem diz qual segredo ou URL está inválido.
- **Push não aparece no iPhone:** o app precisa estar instalado na Tela de Início, com HTTPS e permissão concedida.
- **Coletor desconectado:** veja [docs/RUNBOOK.md](docs/RUNBOOK.md). Nunca tente contornar restrição da conta.
- **Porta 8080 ocupada:** mude `HTTP_BIND` no `.env`.

## Licença
O proprietário ainda não definiu a licença do projeto (todos os direitos reservados até decisão). As dependências de terceiros e suas licenças estão em [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md).
