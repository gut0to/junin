# Changelog

Formato baseado em [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/). Versionamento [SemVer](https://semver.org/lang/pt-BR/).

## [0.1.0-rc.3] — 2026-12-03
### Adicionado
- **Memória em notas ligadas, estilo Obsidian (ADR-009)**, inspirada no RecallVault:
  - memórias com título, texto Markdown com `[[wikilinks]]`, tipo, tags, origem e status;
  - relações com tipo (apoia, contradiz, depende de, relacionada a), backlinks, histórico de substituições e grafo;
  - tela **Memória**: lista, "A revisar", grafo, detalhe com edição, relações e evidência;
  - exportação de vault do Obsidian (zip, exige reautenticação).
- **A IA anota memórias**:
  - ferramentas `recall_memories`, `remember`, `link_memories` e `memory_graph` no assistente e no MCP do Grok Bot;
  - o que a IA escreve é hipótese até você confirmar; ao confirmar uma substituta, a anterior é aposentada sem ser apagada;
  - no chat por regras: "lembre que…" e "o que você sabe sobre…".
- ADR-008: comparação de modelos locais (MiniLM, mpnet, e5-large) e como usar o mpnet.

### Alterado
- A aba Memória do contato usa o novo formato (título e texto) e leva ao detalhe da memória.
- O aviso do assistente agora diz que só as anotações de memória são gravadas direto, como hipótese.

### Corrigido
- O ADR-008 citava o corte de similaridade 0,35. O código usa 0,30 mais uma margem relativa de 0,06.
- Os nomes de esquema OpenAPI de evidência colidiam entre inbox e memória.

## [0.1.0-rc.2] — 2026-12-03
### Adicionado
- **Busca por significado (R19, ADR-008)**, opcional:
  - modo `local` com modelo pequeno multilíngue em CPU (serviço `embedder`, perfil `semantic`, offline, grátis, nada sai do servidor);
  - modo `provider` para APIs compatíveis com OpenAI, como o Gemini, com orçamento e aviso na interface.
- Resultados fundidos com a busca textual (RRF), marcados "por significado". Status real em Ajustes e na busca; o chat interno também usa a busca híbrida.
- Vetores cifrados por linha e apagados com a origem: FK em cascata; revogar ou bloquear um contato apaga na hora; desligar a busca apaga todos.

### Corrigido
- E2E dependente do relógio: login a cada teste estourava o limite de login. Agora a sessão é reaproveitada, sem afrouxar o limite.
- O lock da indexação agora fica numa conexão dedicada. Antes, o unlock podia cair em outra conexão do pool, e a indexação travaria.

## [0.1.0-rc.1] — 2026-12-03
Primeira versão candidata. Testes internos verdes; validações externas pendentes (veja docs/VALIDATION.md e docs/PILOTO.md).

### Adicionado
- **API (FastAPI + PostgreSQL)**:
  - titular único, sessão segura, CSRF e reautenticação;
  - tarefas (listas, checklist, recorrência), agenda interna, notas, projetos e contatos com autorização por contato;
  - busca, assistente com confirmação antes de agir e MCP para o Grok Bot.
- **Ingestão autorizada** com envelope versionado, deduplicação e outbox transacional. Dispatcher com reconciliação e workers Celery idempotentes.
- **Análise de conversas** por regras (padrão) ou LLM opcional com JSON Schema, circuit breaker e orçamento. Alertas com evidência, feedback e reconciliação de obrigações.
- **Scheduler**: lembretes, resumos e follow-ups com quiet hours. Notificações in-app, Web Push e webhook Grok com retentativas e dead-letter.
- **Importação**: CSV (migração do Mindlist) e exportações do WhatsApp com prévia, mapeamento, duplicados e histórico.
- **Privacidade**: cifragem por campo, exclusão com tombstones, exportação, retenção configurável, auditoria, backup cifrado e restore verificado.
- **PWA Next.js** mobile-first e acessível: instalação, service worker sem cache de dados privados e push.
- **Coletor WhatsApp Web** experimental e opt-in (somente leitura, lista autorizada, HMAC e spool cifrado).
- **Transcritor** local opcional (faster-whisper, offline).
- **Infra e operação**:
  - Docker Compose com Caddy e perfis opcionais;
  - scripts de setup, restore, check, E2E e backup-test, mais Makefile;
  - CI com actions pinadas e varredura de segredos;
  - ADR-001..007, RUNBOOK, checklist do piloto e diagrama de fluxo (Excalidraw).

### Corrigido durante a validação
- Página de importação estourava a largura no celular (código longo sem quebra).
- Landmark de navegação do desktop sem nome acessível.
- Transcrição falhava com PyAV 19 (incompatível com faster-whisper 1.2.1); fixado `av<19`.
