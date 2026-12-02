# 12 — Fontes e decisões a confirmar

Consultas realizadas em 02/12/2026. Verificar novamente antes de instalar/integrar, pois SDKs, modelos, planos e termos mudam.

| Fonte | Uso |
|---|---|
| https://docs.grok.com/grok-bot/mcp | MCP, autenticação e transportes suportados |
| https://docs.grok.com/grok-bot/routine-triggers | rotinas e disponibilidade de webhook |
| https://docs.grok.com/grok-bot/skills-routines-and-automations | agendamento e limites do Bot |
| https://docs.grok.com/grok/automations/webhooks | referência de webhook autenticado; confirmar aplicabilidade à rotina do Bot |
| https://docs.x.ai/developers/release-notes | disponibilidade de inferência/structured outputs; conferir modelo atual |
| https://modelcontextprotocol.io/ | especificação MCP e SDKs oficiais |
| https://docs.wwebjs.dev/ | eventos e API não oficial |
| https://wwebjs.dev/guide/creating-your-bot/authentication | LocalAuth e sessão |
| https://www.whatsapp.com/legal/terms-of-service | restrições de acesso automatizado não autorizado |
| https://apps.apple.com/br/app/mindlist-lista-de-tarefas/id1505964697 | funcionalidades do Mindlist, não comprova API/exportação |
| https://developer.apple.com/documentation/usernotifications/sending-web-push-notifications-in-web-apps-and-browsers | requisitos Web Push em iOS |
| https://webkit.org/blog/13878/web-push-for-web-apps-on-ios-and-ipados/ | instalação e permissão de push |
| https://www.planalto.gov.br/ccivil_03/_ato2015-2018/2018/lei/l13709.htm | LGPD, verificar texto vigente |
| https://fastapi.tiangolo.com/ ; https://nextjs.org/docs ; https://docs.celeryq.dev/ | stack técnica |

## Decisões propostas, não fatos confirmados
- PWA em vez de app nativo; agenda interna e importação assistida Mindlist em vez de integração não documentada.
- FastAPI + Next.js + Postgres + Redis/Celery; monólito modular com coletor isolado. Escolha por familiaridade, simplicidade e durabilidade.
- Conta individual inicial, não SaaS público. Monitoramento opt-in por contato, modo importação funcional. WhatsApp Web.js experimental; não usar conta principal sem validação e avaliação dos termos.
- MCP e webhook Grok Bot têm documentação pública, porém não se conhece plano/credenciais/limites da conta de Júnior; testar. Não pressupor API de inferência inclusa no Bot.
- Não encontramos API pública de Mindlist ou exportação completa confirmada; não bloquear entrega por isso.
- Horários, prioridade, retenção e orçamento são defaults ajustáveis; validar com Júnior. Não assumir que ele tem Mac, VPS, domínio ou chave LLM.
- Nenhum código do produto foi implementado ou executado neste pacote; é handoff para Claude Code. Nenhuma integração live testada. Nenhum dado real incluído.
