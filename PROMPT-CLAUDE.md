# Prompt para Claude Code (cole integralmente)

Você vai desenvolver o **Junin**, meu projeto de assistente pessoal inteligente para Júnior. O ZIP contém a especificação completa. Quero o código do aplicativo inteiro, não um planejamento nem uma demonstração. Leia primeiro `LEIA-PRIMEIRO.md` e `CLAUDE.md`, depois todos os documentos, contratos e fixtures.

Trabalhe de forma autônoma neste diretório. Inicialize Git local se necessário e faça commits convencionais a cada marco funcional. Eu mesmo vou publicar o código no Git e testar o aplicativo com o usuário real no final. Não crie remoto, não faça push, não use dados reais nem credenciais no repositório. Preserve a documentação fornecida.

Implemente frontend mobile-first/PWA, backend, banco, migrações, worker, scheduler, coletor opcional WhatsApp, importação Mindlist, inteligência e memória contextual, tarefas, listas, notas, agenda, lembretes, alertas, notificações, busca, contatos, chat interno, MCP e integração opcional Grok Bot, segurança, Docker Compose e CI. As fronteiras da v1 estão em docs/01.

Ordem obrigatória: (1) inspecione ambiente e inicialize versionamento; (2) infra e modelo de dados; (3) auth e CRUD; (4) ingestão e pipeline; (5) IA e alertas; (6) UI e PWA; (7) integrações; (8) segurança, testes, backup e release. Pode reorganizar apenas se documentar dependências e razão. Execute código e testes a cada marco, corrija erros, não me entregue pseudocódigo.

Valide a documentação atual das dependências e do Grok Bot antes de integrar. O conector WhatsApp não oficial é experimental e deve ficar desativado por padrão; não contorne restrições, nem utilize conta real sem autorização. O núcleo deve ser completamente testável com fixtures e importação consentida. Se faltar acesso externo, termine toda implementação testável e liste precisamente o procedimento de validação real, sem fingir sucesso.

No final, quero: app executável, README, `.env.example`, lockfiles, migrações, scripts de operação, CI, testes, registro Git, changelog, `docs/VALIDATION.md` com evidências e pendências externas, e instruções para eu rodar e publicar o repositório. Rode as verificações finais e deixe o working tree limpo. Não encerre após scaffolding: implemente cada requisito P0/P1 até o critério de aceite. Se o limite da sessão impedir finalizar, faça checkpoint honesto, commit do que estiver consistente e deixe instruções exatas de retomada; não declare concluído.

Comece agora pela implementação.
