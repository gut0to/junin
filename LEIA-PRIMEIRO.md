# JUNIN — pacote de desenvolvimento

**Versão da especificação:** 1.0.0 · 02/12/2026

Junin é o secretário pessoal inteligente de Júnior, um profissional que resolve sua rotina pelo WhatsApp e usa Mindlist para listas, tarefas e lembretes. Deve reunir essas informações, compreender contexto, acompanhar compromissos e avisar proativamente, como um assistente pessoal contínuo. O nome do produto é **Junin**, não Júnior, não Grok Bot.

Este pacote é uma especificação executável por um agente de programação, não o código do aplicativo. O proprietário vai executar testes reais e publicar o repositório no Git após o desenvolvimento. O Claude deve construir e testar o aplicativo completo localmente, com commits, sem publicar em remoto.

## Como usar com Claude Code

1. Extraia este ZIP em um diretório novo chamado `junin` (ou entregue a pasta a Claude Code com permissão para editar e rodar comandos).
2. Cole a mensagem de `PROMPT-CLAUDE.md` na conversa do Claude. `CLAUDE.md` contém instruções permanentes para o agente.
3. O Claude deve implementar o produto naquele diretório, preservando os documentos de contexto, usando Git local e registrando evidências de execução.
4. Depois, execute o roteiro de validação de `docs/09-testes-aceitacao.md` e `docs/10-operacao-deploy.md`. Só então publique o repositório privado.

## Índice de implementação

| Arquivo | Responsabilidade |
|---|---|
| CLAUDE.md | Regras inegociáveis do agente |
| PROMPT-CLAUDE.md | Ordem de execução para Claude Code |
| docs/01-produto.md | Visão, escopo e requisitos de negócio |
| docs/02-arquitetura.md | Serviços, fluxos, confiabilidade e repositório |
| docs/03-dados-api.md | Modelo de dados, REST, autenticação e invariantes |
| docs/04-whatsapp.md | Coleta autorizada, filtros, sessão, reconexão e alternativas |
| docs/05-inteligencia.md | Classificação, memória, follow-up e alertas |
| docs/06-grok-mcp.md | MCP, webhooks, rotinas e fallback |
| docs/07-interface-migracao.md | UX, PWA, agenda, listas e migração Mindlist |
| docs/08-seguranca.md | LGPD, permissões, proteção de dados e ameaças |
| docs/09-testes-aceitacao.md | Testes e critérios de entrega |
| docs/10-operacao-deploy.md | Infraestrutura, configuração, backups e runbooks |
| docs/11-git-entrega.md | Commits, CI, release, handoff |
| docs/12-fontes-decisoes.md | Fontes, riscos e decisões de projeto |
| contracts/ | JSON Schemas e exemplos de configuração |
| fixtures/ | Cenários inteiramente fictícios para testar |
| prompts/ | Instruções para IA, separadas do código |

Prioridade em conflitos: segurança e autorização > requisitos e contratos > decisões técnicas > exemplos. Não inventar credenciais nem afirmar que uma integração real foi validada sem evidência.
