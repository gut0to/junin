# ADR-004 — Modelo de segurança e retenção

- **Status:** aceito (v0.1.0-rc.1)
- **Data:** 2026-12-03

## Contexto
O Junin guarda conversas de terceiros, que são dados pessoais tratados pelo titular (LGPD). Esses dados não são confiáveis: o conteúdo de uma mensagem nunca é instrução para o sistema nem para a IA.

## Decisão
- **Conta e sessão.**
  - Titular único sem cadastro público; senhas com Argon2id.
  - Sessão em cookie `HttpOnly`, `SameSite=Lax`, com o prefixo `__Host-` e `Secure` quando a URL é HTTPS.
  - CSRF por token HMAC em cabeçalho nas operações que alteram estado.
  - Ações sensíveis (vincular WhatsApp, tokens MCP, exclusões, exportação) exigem reautenticação nos últimos `REAUTH_WINDOW_MINUTES`.
- **Cifragem em repouso por campo.**
  - AES-256-GCM, com dado associado `workspace:finalidade` (um texto copiado para outra linha ou workspace não abre) e versão de chave para rotação (`DATA_ENCRYPTION_KEYS_PREVIOUS`).
  - Cobre corpos de mensagem, identificadores de contato e transcrições.
  - As buscas por identificador usam HMAC (`lookup_hash`), nunca texto puro.
- **Busca.**
  - Não existe índice de mensagens em texto puro.
  - A busca em mensagens decifra e compara um número limitado de mensagens recentes, só de contatos ainda autorizados (`MESSAGE_SCAN_LIMIT`).
  - Tarefas, notas, eventos e contatos usam ILIKE.
  - A busca semântica é opcional, com vetores cifrados e removidos com a origem (ADR-008).
- **Retenção configurável.**
  - Mensagens: 90 dias. Binários de áudio: 24 h após a transcrição. Auditoria: 180 dias. Backups: 14 dias.
  - O expurgo roda no scheduler.
- **Exclusão.**
  - Excluir um contato ou todo o conteúdo apaga os dados e grava uma *tombstone* (só IDs e hash, sem conteúdo).
  - O restore reaplica as tombstones, para que um backup antigo não ressuscite dados apagados.
- **Auditoria:** eventos de segurança (login, consentimento, tokens, exportações, exclusões) sem conteúdo.
- **Logs:** JSON sem corpos, telefones, QR ou termos de busca. O Caddy não tem log de acesso.
- **Rede:**
  - Só o Caddy publica portas.
  - `/internal` responde 404 na borda.
  - Postgres e Redis ficam em rede interna (`internal: true`).
- **IA e terceiros:**
  - O conteúdo vai como dado delimitado, com saída validada por JSON Schema.
  - O webhook do Grok leva só IDs, e o Bot busca o contexto via MCP autenticado.

## Alternativas consideradas
- **Cifragem de disco inteiro apenas:** não protege contra dump lógico nem backup copiado. Complementar, não substituto.
- **Índice full-text de mensagens:** busca melhor, mas cria uma cópia em texto puro. Rejeitado na v1.

## Consequências
- Perder `DATA_ENCRYPTION_KEY` torna os dados cifrados ilegíveis. O setup e o README pedem cópia fora do servidor.
- A busca em mensagens antigas é limitada (documentado na interface).

## Reversibilidade
Média. Trocar a chave exige rotação (suportada). Um índice de busca pode ser adicionado depois, como decisão explícita.
