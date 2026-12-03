# ADR-006 — Grok Bot: MCP autenticado, webhook mínimo e independência do núcleo

- **Status:** aceito (v0.1.0-rc.1). A validação com a conta Grok real está **pendente**.
- **Data:** 2026-12-03

## Contexto
O titular quer usar o Grok Bot. A documentação pública descreve MCP remoto e gatilhos de rotina, mas o plano, os limites e as credenciais da conta são desconhecidos. O Grok não pode virar banco de dados nem agendador crítico.

## Decisão
- **Servidor MCP** (Streamable HTTP em `/mcp`):
  - Autenticado por token Bearer por workspace, revogável, com escopo `read` ou `write`. Prefixos `jn_r_`/`jn_w_`.
  - Só o hash do token é guardado. O token é exibido uma única vez, e criá-lo exige reautenticação.
  - Os tokens são criados pelo titular em **Ajustes › Integrações** e guardados no banco. Isso **diverge** do `contracts/env.example` (`MCP_READ_TOKEN`/`MCP_WRITE_TOKEN`) para permitir vários clientes, revogação individual e auditoria sem reiniciar o servidor. `MCP_ENABLED` liga ou desliga o servidor.
  - As ferramentas MCP reutilizam os mesmos serviços da API e do chat (`junin.services.tools`).
  - Ações de escrita pedem escopo `write`.
- **Webhook de rotina** (`GROK_WEBHOOK_*`), opcional:
  - Envia só `{event_id, alert_id, priority, occurred_at}`, sem conteúdo.
  - Destino HTTPS dentro de `GROK_WEBHOOK_ALLOWED_HOSTS`, com bloqueio de IP privado e loopback (proteção contra SSRF).
  - Um 2xx significa "aceito", não "usuário avisado".
- **Fallback:** a inbox, o scheduler, o push e o histórico funcionam sem o Grok. A falha do webhook entra na dead-letter do canal, sem afetar os demais.

## Alternativas consideradas
- **Tokens fixos por variável de ambiente:** mais simples, mas sem revogação individual nem auditoria de uso. Substituído.
- **Mandar o conteúdo no webhook:** vazaria dados para fora do controle do titular. Rejeitado.

## Consequências
- O titular precisa colar a URL `https://<domínio>/mcp` e o token no Grok Bot. Isso exige HTTPS público, que não existe em uso só local.

## Reversibilidade
Alta. `MCP_ENABLED=false` e a revogação dos tokens desligam a integração.
