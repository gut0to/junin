# Changelog

Formato baseado em [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/). Versionamento [SemVer](https://semver.org/lang/pt-BR/).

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
