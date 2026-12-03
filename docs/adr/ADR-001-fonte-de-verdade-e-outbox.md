# ADR-001 — PostgreSQL como fonte de verdade e fila transacional (outbox)

- **Status:** aceito (v0.1.0-rc.1)
- **Data:** 2026-12-03

## Contexto
Mensagens autorizadas, tarefas, lembretes e alertas não podem se perder quando Redis, worker ou um provedor externo caírem. O piloto roda em um único servidor, sem equipe de operação.

## Decisão
- PostgreSQL é a única fonte de verdade. Redis é apenas broker, sem persistência no compose (`--save ""`, `--appendonly no`).
- A ingestão grava a mensagem e o evento de outbox **na mesma transação**. A API responde sucesso só depois do commit.
- O `dispatcher` (`junin dispatcher`) lê o outbox no Postgres e publica IDs no Redis.
  - A reconciliação republica jobs pendentes ou com lease expirada.
  - Publicação duplicada é esperada.
  - O worker obtém lease por job e processa de forma idempotente.
- O mesmo loop executa o tick do scheduler a partir do banco. O `beat` do Celery é redundante, não crítico: se o Redis ficar fora, nada vence sem ser recuperado ao voltar.
- Entregas (push, webhook) têm tentativas registradas, backoff com jitter e dead-letter por canal. Uma falha em um canal não afeta os outros.

## Alternativas consideradas
- **Fila só no Redis/Celery:** perde trabalho se o Redis cair entre o commit e a publicação. Rejeitada.
- **Postgres LISTEN/NOTIFY sem broker:** viável, mas o Celery já resolve concorrência, retries e limites; ficaria para uma versão sem Redis.
- **Exactly-once:** não é prometido. A idempotência é por chaves únicas (dedupe de mensagens, ocorrências e eventos de notificação).

## Consequências
- Há um serviço a mais (`dispatcher`), mas a recuperação não depende da fila.
- Os testes cobrem: publicação duplicada, lease expirada, Redis indisponível e reprocessamento sem duplicar alertas.

## Reversibilidade
Alta. O outbox é uma tabela; trocar o broker exige só um novo publicador.
