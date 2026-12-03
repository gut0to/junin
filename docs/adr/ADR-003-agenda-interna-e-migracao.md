# ADR-003 — Agenda interna, recorrência e migração assistida do Mindlist

- **Status:** aceito (v0.1.0-rc.1)
- **Data:** 2026-12-03

## Contexto
O titular usa o Mindlist, que não tem API pública nem exportação completa confirmada. Uma agenda externa (Google, iCloud) exigiria credenciais e sincronização bidirecional, fora do escopo do piloto.

## Decisão
- **Agenda interna.**
  - Eventos com hora ou de dia inteiro, guardados em UTC com o fuso IANA do evento. A exibição e a edição são no fuso do workspace (padrão `America/Sao_Paulo`), independentes do fuso do aparelho.
  - Na mudança de horário de verão, um horário inexistente avança, como `zoneinfo` com `fold=0`.
- **Recorrência:** subconjunto validado de RRULE, expandido sob demanda (`junin/recurrence.py`):
  - `FREQ=DAILY|WEEKLY|MONTHLY`, com `INTERVAL`;
  - `BYDAY` (só na semanal);
  - `COUNT` **ou** `UNTIL`.
  Recorrência anual e regras mais complexas ficam fora da v1.
- **Edição de série:**
  - `PATCH` edita a série inteira.
  - Uma ocorrência isolada pode ser **cancelada** ("Cancelar só esta ocorrência", guardada em `exdates`).
  - Para alterar uma única ocorrência, o titular a cancela e cria um evento avulso. São dois passos: não há "separar" automático na v1.
  - Não há "esta e as seguintes": isso equivale a encerrar a série (`UNTIL`) e criar outra.
- **Conflitos:** sobreposições são sinalizadas na visão da semana. Nada é bloqueado.
- **Migração do Mindlist:** importação de CSV com:
  - prévia;
  - mapeamento de colunas;
  - detecção de duplicados (hash do conteúdo);
  - modo "tudo ou nada" ou "parcial";
  - histórico de lotes.
  O formato sugerido está em `fixtures/mindlist-import.csv`. Sem exportação oficial, o titular monta o CSV ou usa o que o app permitir exportar.

## Alternativas consideradas
- **Sincronizar com Google Calendar ou CalDAV:** credenciais OAuth, conflitos bidirecionais e risco de vazamento. Fica para depois do piloto.
- **Biblioteca RRULE completa (`dateutil.rrule` sem restrição):** aceitaria regras que a UI não sabe exibir nem editar. Mantido só o subconjunto validado.

## Consequências
- A UI só oferece o que a API sabe recalcular. Regras importadas fora do subconjunto são rejeitadas na prévia.

## Reversibilidade
Média. Exportar para ICS é aditivo. A sincronização externa exigiria uma tabela de mapeamento de IDs.
