# 01 — PRD / Produto

## Contexto e proposta
Júnior trabalha principalmente pelo WhatsApp e organiza tarefas no Mindlist. O volume de conversas torna difícil perceber prazos, cobranças, promessas, reuniões e retornos esquecidos. Junin é um secretário pessoal de uso individual, não um chatbot de atendimento, um CRM obrigatório ou um robô que responde por ele. O sistema deve preservar a rotina atual e exigir pouca digitação.

## Escopo da v1
P0 = essencial; P1 = obrigatório para a entrega completa da v1; P2 = futuro, não implementar às custas de P0/P1.

| ID | Pri | Requisito verificável |
|---|---|---|
| R01 | P0 | Onboarding seguro, login, logout, recuperação administrativa local, configurações pessoais e isolamento de workspace |
| R02 | P0 | Ingestão de mensagens autorizadas via importação ou coletor experimental opcional; entrada e saída individuais; filtro de grupos antes da persistência |
| R03 | P0 | Deduplicação, ordenação por horário da origem, estado de conexão e diagnóstico real |
| R04 | P0 | Classificar cobrança, solicitação, promessa, reunião, prazo, confirmação, cancelamento, follow-up e casual; evidência e confiança |
| R05 | P0 | Inbox de alertas com prioridade, origem, leitura, arquivamento, adiar, resolver, feedback e agrupamento |
| R06 | P0 | Tarefas e listas com CRUD, prioridade, vencimento, checklist, recorrência, busca e status |
| R07 | P0 | Notas com CRUD, tags, vínculos com contato/tarefa/projeto, pesquisa e lixeira |
| R08 | P0 | Agenda dia/semana/mês, compromissos, conflitos, data/hora, recorrência e confirmação de sugestões |
| R09 | P0 | Lembretes persistentes, recorrentes, adiáveis, in-app e Web Push; não depender de navegador aberto |
| R10 | P0 | Resumo diário, acompanhamento de promessas e follow-up; regras personalizáveis e horário silencioso |
| R11 | P0 | Contatos e histórico permitido, busca textual, memória com origem, correção pelo usuário |
| R12 | P0 | Importador CSV/JSON/TXT com preview, deduplicação, relatório, rollback por lote quando seguro |
| R13 | P0 | PWA mobile-first, telas completas, estados reais, acessibilidade, instalação e notificações |
| R14 | P0 | Configuração do provedor LLM e processamento estruturado, budget, degradação funcional sem chave |
| R15 | P0 | Privacidade, opt-in, bloqueio por contato, exportação e exclusão; trilha de auditoria sem conteúdo sensível |
| R16 | P1 | Chat interno consultando dados e criando tarefas/notas/lembretes; ações sensíveis exigem confirmação |
| R17 | P1 | MCP remoto autenticado, integração opcional Grok Bot e entrega via webhook quando disponível |
| R18 | P1 | Áudios autorizados: download limitado e transcrição local opcional, status e reprocessamento |
| R19 | P1 | Projetos simples, contexto por contato, busca híbrida quando embeddings configurados |
| R20 | P1 | Operação reproduzível, backup/restore, observabilidade, CI e testes automatizados |
| R21 | P2 | Google Calendar/Gmail/Notion/Todoist sincronizados; aplicativo nativo; multiempresa comercial; assinatura; respostas automáticas (não previstas) |

## Regras de comportamento
- Por padrão monitoramento desligado; Júnior escolhe quais contatos profissionais deseja incluir, podendo revogar qualquer um. Nunca grupos, comunidades, canais, status, contatos bloqueados ou conversas pessoais não autorizadas. Nada de monitoramento escondido.
- Uma mensagem importante gera no máximo um alerta ativo por assunto; mensagens subsequentes atualizam esse alerta. Urgência não é sinônimo de palavra-chave.
- Mensagens enviadas pelo próprio usuário são fonte de promessas; um pedido recebido não significa automaticamente obrigação aceita.
- Separar quem deve agir: `owner`, `contact`, `unknown`. Separar pedido, promessa, confirmação, hipótese e resolução declarada. Pagamento alegadamente realizado não equivale a comprovante verificado.
- Tarefas inferidas, reuniões ambíguas ou encerramentos aparecem como sugestões revisáveis. Lembrete explícito do usuário autenticado pode ser criado diretamente; nunca executar instrução de terceiro como comando.
- Exibir evidência: trecho permitido e link interno para a origem, sem atribuir informação falsa ao contato. Informações não verificadas marcadas como tal.
- Rotinas iniciais configuráveis: resumo 07:30, meio-dia opcional, fechamento 18:30, preparação 30 min antes de evento confirmado; silencioso 22:00–07:00, exceções críticas opt-in.
- Júnior usa iPhone; web desktop também precisa funcionar. O app deve continuar funcional sem a integração externa e jamais exibir falso estado conectado.

## Métricas de piloto (metas, não resultados garantidos)
- Captura: 0 mensagens de grupo persistidas nos testes; 0 duplicações em replays; perda visível por lacunas, não promessa de sincronização perfeita.
- Classificação: dataset rotulado de pelo menos 60 exemplos fictícios e casos revisados pelo titular; precisão alvo >= 85% para alertas altos, recall alvo >= 85% para obrigações críticas; reportar matriz de confusão e limitações.
- UX: criar tarefa em até 3 ações principais; alerta leva à origem; um único toque para concluir tarefa; alertas descartados devem reduzir repetição.
- Operação: processamento assíncrono, recuperação após reinício e backup restaurável. Meta p95 ingestão->alerta < 60 s em carga de piloto com dependências disponíveis, medir sem inventar números.
