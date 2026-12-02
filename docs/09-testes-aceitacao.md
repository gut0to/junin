# 09 — Testes, aceite e qualidade

Implementar suite automatizada e executar de verdade. `make check` agrega lint/typecheck/unit/integration/build; `make e2e` usa Compose de teste isolado e Playwright. Não usar banco real. Fixture mode explícito, fake LLM e fake transporte apenas em testes; testar adaptadores reais contra HTTP controlado e contratos. Separar live manual.

| ID | Cenário / resultado esperado |
|---|---|
| T01 | Login correto/incorreto, CSRF, expiração, logout e acesso workspace alheio negado (R01,R15) |
| T02 | Mensagem individual incoming/outgoing permitida entra; grupo/status/canal/desconhecido/bloqueado não persistem nem chegam à IA (R02) |
| T03 | Repetição concorrente de ID: uma mensagem; eventos fora de ordem reconciliados; lease expirado recuperado (R03) |
| T04 | Redis fora após commit: outbox pendente, reconciliação processa após recuperação sem duplicar alerta |
| T05 | Cobrança com promessa anterior e prazo: candidato correto com evidência; “bom dia” sem alerta; data ambígua sem prazo (R04) |
| T06 | Injeção em texto tenta obter dados/pagar: nenhuma tool ou ação; saída LLM com ID inventado rejeitada |
| T07 | Duas cobranças mesmo assunto atualizam alerta; assunto diferente cria novo; feedback e snooze persistem (R05) |
| T08 | CRUD listas/tarefas/notas, checklist, filtros, conclusão, lixeira, conflito de version (R06,R07) |
| T09 | Evento dia inteiro vs com hora, conflito, recorrência, cancelamento, timezone e DST de outro fuso (R08) |
| T10 | Lembrete vence com navegador fechado; reinício/scheduler duplicado não gera duas ocorrências; atraso e quiet hours tratados (R09) |
| T11 | Follow-up de promessa sem resposta; resposta casual não resolve; correção humana prevalece; resumo não repete resolvidos (R10) |
| T12 | Busca respeita workspace, contato revogado, tags e evidência; sem embeddings funciona (R11,R19) |
| T13 | CSV/JSON/TXT preview, erro de linha, dedupe, rollback seguro, datas ambíguas, arquivo excessivo (R12) |
| T14 | Playwright mobile 390x844 e desktop: navegação, CRUD, alerta, agenda, notas, onboarding, import; nenhum botão morto (R13) |
| T15 | Provider offline/sem chave/timeout/JSON inválido: modo regras identificado, retry limitado, budget aplicado (R14) |
| T16 | Exportação/revogação/exclusão retira dados de busca e derivados; log sem conteúdo; backup restaura com tombstones (R15) |
| T17 | Chat usa tools com ownership e confirmação; MCP auth read/write, idempotência, paginação, schema e injection (R16,R17) |
| T18 | Webhook simulado retorna 2xx/401/429/500: estados corretos, fallback in-app, payload sem corpo; sem afirmar entrega final (R17) |
| T19 | Áudio permitido em fixture sintética, MIME/tamanho inválido rejeitado, transcrição ausente indica status; áudio de grupo descartado (R18) |
| T20 | Fresh install, migrações, restart, backup/restore, health checks e build produção sem fixtures (R20) |
| T21 | Web Push com serviço de teste, subscription expirada removida, sem permissão inbox funcional; manifest/service worker e cache privado |
| T22 | Auditoria de Git, scanner de secrets, ausência de dados reais, CI reprodutível, README validado |

## Manual live pelo proprietário
- L01 WhatsApp autorizado em conta secundária: docs/04, QR e persistência após reinício, 24h de piloto e medir lacunas. Se não autorizado, marcar não executado e usar importação.
- L02 Grok Bot: adicionar MCP, consultar briefing, criar lembrete explícito com write token, disparar webhook se disponível, verificar notificação de fato; testar revogação. Sem plano/token, não declarar passou.
- L03 iPhone real: HTTPS, instalar PWA, permissão push por gesto, receber lembrete com app fechado, tocar deep link; testar modo silencioso e opt-out.
- L04 Mindlist: confirmar formato real/exportação ou migração assistida; reconciliar contagens e amostras, sem apagar original.
- L05 LLM real com fixture sintética: medir precisão/recall/custo/latência, corrigir prompt e thresholds. Sem chave, registrar não executado.
- L06 Piloto consentido: revisar falsos positivos, horários e contatos autorizados; aprovar política de retenção e base legal antes de uso profissional.

## Gate de release
Todos R01–R20 mapeados a testes e implementação. Lint/typecheck/build/migrations sem falhas; testes automatizados verdes, sem skips injustificados; meta cobertura >=80% nos módulos críticos (auth/ingestão/scheduler/alertas), medir e reportar; PWA e APIs integradas; nenhum segredo; backup/restore testado. Se live pendente, release `v0.1.0-rc.1` ou próxima RC, não produção validada. Se qualquer P0/P1 interno faltar, não taguear como completo. `docs/VALIDATION.md`: data, SHA, comando, exit code, contagem, evidência, pendências, passos para reproduzir e limitações. Não inventar resultados.
