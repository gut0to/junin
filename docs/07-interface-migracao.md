# 07 — Interface, PWA e migração

## Identidade
Nome Junin. Tom humano, direto, brasileiro, sem frases de marketing. Interface inspirada na simplicidade do Mindlist, sem copiar marca ou assets. Mobile-first, desktop responsivo, tema claro/escuro, tipografia de sistema, fundo off-white, verde profundo #244A3D, acento #629A80, vermelho somente para urgências, contrastes WCAG AA. Ícone original simples com J estilizado, SVG e PNG 192/512 + maskable. Sem excesso de gráficos, gradientes, emojis ou cartões decorativos. Usar datas em pt-BR.

## Rotas e UX
| Rota | Conteúdo funcional |
|---|---|
| /login | login, erro claro, recuperação via administrador |
| /onboarding | consentimento, timezone, origem, importar dados, configurar push e status |
| / | Hoje: agenda, tarefas vencidas, alertas importantes, resumo e captura rápida |
| /inbox | filtros, contagem não lidos, evidência, prioridade, adiar, resolver, feedback, paginação |
| /tasks | listas, hoje/próximas/atrasadas/concluídas, recorrência, checklist, edição rápida |
| /calendar | dia, semana, mês, eventos e sugestões, conflitos, lembretes |
| /notes | notas, busca, tags, pins, editor seguro, lixeira |
| /contacts | lista, opt-in, contexto, conversas autorizadas, pendências, projetos |
| /projects | projetos e vínculos, status, tarefas e notas |
| /search | busca global textual e semântica quando disponível; filtros por origem |
| /assistant | chat contextual, evidências, ferramentas, histórico, confirmação de ações |
| /settings | perfil, horários, alertas, integrações, orçamento, privacidade, importação e diagnóstico |

Mobile: barra inferior Hoje, Inbox, Tarefas, Agenda, Mais; botão de captura rápida permite tarefa/nota/lembrete. Desktop: sidebar e painel central. Preferir comandos comuns em até três interações. Estados loading, empty, error com retry, offline, disabled e partial real. Formulários validados em pt-BR; confirmação destrutiva; navegação por teclado, focus ring, labels, touch targets >=44px. Não deixar botões sem handler. Usar badges de status, nunca fingir conectado.

## PWA
Manifest standalone, ícones, service worker versionado, app shell estático, offline mostra estado e não inventa dados. Não cachear API autenticada, mensagens, notas ou QR; `Cache-Control: no-store` para conteúdo privado. Não implementar mutação offline silenciosa na v1. Push VAPID e subscription management; solicitar permissão só por gesto explícito, instruir instalação na tela inicial iOS 16.4+ e HTTPS. Notificação lockscreen padrão genérica “Junin: você tem uma atualização importante”, sem texto financeiro; deep link interno exige sessão. Se não instalada ou sem permissão, inbox funciona. Remover subscription expirada/revogada e dedup por event_id. Teste real no iPhone é obrigatório para validar push end-to-end.

## Migração Mindlist
App Store confirma tarefas, listas, recorrência, lembretes e iCloud. Não há API/exportação completa confirmada. Não tentar acessar iCloud privado, backups cifrados ou credenciais do titular por meios não autorizados. Primeiro verificar com Júnior no app se há exportar/compartilhar; se houver, mapear formato real; se não, captura manual assistida/CSV a partir dos dados que o titular fornece. Sem alegar sincronização automática.

Importador suporta CSV UTF-8 (vírgula ou ponto e vírgula, preview de separador), JSON e TXT (notas ou exportação WhatsApp no formato explicitamente suportado; reconhecer variantes pt-BR e rejeitar ambiguidades). Mapear títulos, corpo, listas, tags, prioridade, conclusão, datas, recorrência, timezone, reminders, IDs quando fornecidos. Datas `YYYY-MM-DD` ou ISO 8601 com offset; formatos locais exigem preview e confirmação. Não inventar datas ausentes. Importar notas, tarefas, eventos e lembretes com validação de referência. `fixtures/mindlist-import.csv` é formato sugerido do Junin, não exportação nativa confirmada do Mindlist.

Fluxo: carregar arquivo com limites (10MB/10k linhas iniciais), detectar, preview, mapear colunas, revisar erros/duplicatas, confirmar, gravar lote transacional ou reportar parcial explicitamente, mostrar totais. Idempotência por hash de lote e external_id/fingerprint normalizado; não fundir títulos iguais automaticamente sem confirmação. Rollback apenas objetos criados pelo lote e não editados desde então; listar conflitos. Arquivo temporário protegido e excluído após importação. Exportação CSV/JSON do Junin permite saída futura. Validação manual: comparar contagens e amostras, conservar Mindlist até titular confirmar migração, não apagar dados de origem.
