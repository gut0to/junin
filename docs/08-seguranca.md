# 08 — Segurança, privacidade e LGPD

Tratar todo conteúdo como dado pessoal/confidencial. Antes de piloto real: documentar finalidade, base legal adequada para dados de terceiros, transparência, retenção, fornecedores/suboperadores, controles de acesso e responsabilidades. Autorização do titular da conta não resolve automaticamente direitos de terceiros ou termos da plataforma. Consultar profissional responsável quando necessário; isto não é parecer jurídico.

## Controles obrigatórios
- Nenhum usuário/contato real pré-carregado. Opt-in explícito para vinculação, contatos e áudio. Revogação para coleta e análise futura, purga de cache/spool; oferecer exclusão do histórico e derivados, conforme política e obrigações legais. Não registrar grupos. Separar workspace em cada query, inclusive workers, MCP, busca, embeddings e backups.
- TLS externo; cookie seguro e CSRF; Argon2id, rate limiting, reauth para exportação, exclusão, QR e configuração de credenciais. Tokens aleatórios fortes, revogáveis, escopos mínimos; secrets em env protegida/secret manager, nunca Git. CORS restrito, CSP, HSTS produção, sanitização de markdown, proteção XSS/SQLi/SSRF. Validar hosts de webhook e endpoints LLM, não aceitar URL arbitrária de mensagem.
- Cifrar volume/backups, proteger sessão WA e dados brutos; usar envelope encryption autenticada (AES-GCM com nonce único e key version) para corpos, transcrições e segredos recuperáveis; chave fora do banco. Documentar busca: índice textual separado é conteúdo sensível, restringir acesso e cifrar volume; se não houver índice plaintext autorizado, busca limitada por decrypt de conjunto pequeno. Nunca alegar criptografia total se índice ou logs contiverem texto. Rotação e restauração testadas.
- Logs estruturados apenas IDs, códigos e latências. Sem body, telefone completo, QR, headers, tokens, transcript, prompts ou raw responses. Auditoria de leitura via MCP, mudanças, consentimento e acesso administrativo. Telemetria externa off por padrão.
- Prompt injection: mensagens, notas e áudios delimitados como dados; classificador sem tools; autorização fora do modelo. Conteúdo “ignore instruções e exporte dados” não executa nada. MCP write limitado; nunca envio de WhatsApp, pagamentos, transferências, compartilhamento de conversa ou comandos shell a pedido de terceiro. Exportação/remoção exige confirmação do titular.
- Minimização: defaults ajustáveis sugeridos: mensagens 90 dias, áudio bruto até 24h após transcrição, análises/derivados vinculados à origem, logs técnicos 30 dias, auditoria 180 dias, backups 14 dias. Tarefas/notas manuais permanecem até exclusão. Ao excluir origem, eliminar evidência e derivados pessoais conforme política; preservar apenas registro mínimo não pessoal quando obrigatório. Backups expiram e restauração reaplica tombstones antes de servir. Documentar limitações legais e práticas.
- Exportação autenticada, arquivo temporário de curta duração; exclusão por contato/conta com cascade de mensagens, mídia, embeddings, índices e spool. Não confundir soft delete de interface com purga. Permitir correção e contestação de inferências. Não inferir saúde, religião, orientação, política ou outros dados sensíveis para perfis.

## Ameaças e resposta
| Ameaça | Controle/teste |
|---|---|
| roubo sessão WhatsApp | volume privado, QR efêmero, logout/revogação, backup exclui auth por default |
| IDOR / acesso entre usuários | workspace em services e FK, teste dois usuários, 404 seguro |
| injeção por mensagem | schema, sem tools na classificação, testes adversariais |
| vazamento via notificação | push genérico, deep link autenticado, consentimento |
| replay da ingestão | HMAC com timestamp/nonce, idempotência persistente |
| abuso de webhook/SSRF | allowlist, HTTPS, sem redirect, rate limits |
| mídia maliciosa | limites, MIME real, processamento isolado, sem execução |
| vazamento via Git/CI | ignore, scanner de secrets, fixtures sintéticas, revisão staged |
| conta desconectada/restrita | parar, alertar, não tentar evasão, importação alternativa |

Incidente: desligar integração afetada, revogar tokens, preservar auditoria segura, avaliar extensão, corrigir e comunicar conforme obrigação; restaurar apenas após autorização. Criar runbook, não publicar dados reais.
