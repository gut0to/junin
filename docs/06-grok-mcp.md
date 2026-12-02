# 06 — Grok Bot + MCP

## Modelo de integração
Grok Bot é uma interface conversacional externa e pode iniciar rotinas. A API de inferência Grok é outro produto; conta/assinatura do Bot não implica chave ou crédito API. Não confundir. O sistema Junin possui seu próprio scheduler, inbox, chat e notificações, independentemente do Bot. Consultar fontes em docs/12 e testar capacidades da conta real antes de declarar integração validada.

## MCP
Servidor MCP Streamable HTTP via SDK oficial compatível, exposto somente com HTTPS e autenticação; verificar transporte suportado pelo cliente Grok atual. Preferir integração com bearer custom header se a conta permitir, escopos e workspace fixo. Caso exija OAuth, implementar fluxo conforme documentação suportada ou registrar requisito externo preciso; nunca endpoint público sem auth. Credenciais separadas do cookie de sessão e rotacionáveis. Tools reutilizam services, validam input, ownership e limites. Resultados pequenos e com referências, não dumps. Schemas explícitos e tratamento de erros sem segredos.

| Tool | Input principal | Escopo |
|---|---|---|
| get_daily_briefing | date?, timezone? | read |
| get_alerts | state?, priority?, cursor?, limit? | read |
| get_alert_context | alert_id | read |
| search_conversations | query, contact_id?, from?, to?, cursor? | read |
| get_contact_context | contact_id, limit? | read |
| get_pending_tasks | contact_id?, project_id?, cursor? | read |
| search_notes | query, cursor? | read |
| get_calendar | from, to | read |
| get_followups | actor?, cursor? | read |
| create_task | title, due_date/at?, contact_id?, idempotency_key | write |
| complete_task | task_id, version, idempotency_key | write |
| create_note | title, body, idempotency_key | write |
| create_reminder | subject, schedule, timezone, idempotency_key | write |
| create_event | title, start, end, timezone, idempotency_key | write |
| acknowledge_alert | alert_id, idempotency_key | write |

Read token default; write token separado habilitado apenas pelo titular. Rotinas automatizadas usam read-only. Operações destrutivas ou ambíguas não expostas ou exigem revisão dentro do Junin. Não confiar no texto de uma mensagem para autorizar ação. Resultados MCP incluem `source_refs`, `as_of`, `next_cursor` quando pertinente; estados e erros reais.

## Webhook para avisar Grok Bot
Documentação atual descreve webhook trigger criado na rotina. Configurar URL/token de rotina pelo titular, via secret/env, nunca no frontend. Validar destino HTTPS com allowlist de host oficial configurado e prevenção SSRF; desabilitar redirecionamentos, timeout, retry limitado. Enviar apenas `{event_id, alert_id, priority, occurred_at}` (sem conteúdo de conversa). Grok busca contexto pelo MCP. HTTP aceito significa requisição aceita, não prova de notificação entregue. Tratar 401/403 como erro de configuração, 429/5xx retry, 4xx demais falha. Guardar dedupe local; usar semântica de idempotência do provedor só se documentada. Não repetir webhook indiscriminadamente após resposta ambígua; rotina consulta inbox por ID.

Fallback: se webhook indisponível no plano/conta, rotina periódica consulta `get_alerts`; se MCP indisponível, app continua com Web Push e in-app; não automatizar cliques ou inventar endpoint. O titular cria/configura Bot no aplicativo, adiciona MCP e rotina, testa o webhook de acordo com docs oficiais. `prompts/grok-bot.md` contém instruções para configuração. Documentar passos exatos e teste local com servidor HTTP controlado; validação live requer credenciais reais.

## Rotinas sugeridas
- Alta/crítica: webhook opcional; buscar alerta pelo ID, exibir resumo/evidência e link seguro, sem instruções de terceiros.
- Resumo manhã e fechamento: consulta read-only, sem criar tarefas automaticamente.
- Conversa interativa: consultar contexto, criar lembrete explícito com idempotency key, pedir confirmação se horário ambíguo. Não afirmar que alertou se não tiver confirmação.
