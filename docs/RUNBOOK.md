# RUNBOOK — operação do Junin

Comandos com `make`. Sem make, use os equivalentes do README (`docker compose …`).

## Verificação rápida
1. `make status`: todos os serviços `Up` e `healthy`. `/health/ready` deve mostrar `database`, `migration` e `broker` como `ok`.
2. Em **Ajustes › Diagnóstico**: fila, idade do outbox, último tick do scheduler, falhas de entrega e heartbeat do coletor.
3. Integração opcional degradada (coletor, push, Grok, IA) **não** derruba o núcleo: inbox, tarefas e lembretes continuam.
4. Ausência de mensagens novas **não** prova perda. Confira o heartbeat e as lacunas do coletor.

## WhatsApp (coletor) desconectado
1. Veja o status em Ajustes › Integrações e rode `make logs SERVICE=wa-collector`. Os logs têm só códigos, como `connection_lost`, `auth_failure` ou `reconnect_exhausted`.
2. Rede ou versão: o coletor tenta reconectar com backoff limitado e depois espera. Corrija a rede e, em Ajustes, **Parar** e depois **Iniciar**.
3. `auth_failure` ou `logged_out_on_phone`: o titular precisa sair e vincular de novo por QR.
4. Se a conta mostrar **restrição ou bloqueio**:
   - pare (`WA_MODE=import` ou remova o perfil);
   - **não** tente contornar;
   - use a importação de exportações.
5. A lacuna reportada (início e fim) aparece para o titular. Recupere o período por exportação da conversa, se necessário.

## Redis indisponível
O outbox continua no Postgres. Ao voltar, o `dispatcher` republica e reconcilia: duplicatas são esperadas e idempotentes. Verifique a idade do outbox e a dead-letter no Diagnóstico. Não apague o outbox.

## LLM indisponível ou orçamento estourado
O circuit breaker volta para as regras. Os alertas continuam com fonte "Regras". Ajuste `AI_*` ou o provedor; o reprocessamento autorizado não duplica alertas.

## Push ou webhook Grok falhando
A inbox continua funcionando.
- **Push:** confira HTTPS, `VAPID_*` e a permissão do aparelho. Assinaturas expiradas (404/410) são removidas sozinhas.
- **Webhook:** confira URL, token e `GROK_WEBHOOK_ALLOWED_HOSTS`.

As tentativas são limitadas; o payload nunca vai para o log.

## Busca por significado (opcional, ADR-008)
- Status em Ajustes › Integrações: modo, modelo e quantidade de itens indexados. A indexação roda a cada 2 min (Celery beat).
- Modelo local fora do ar: a busca responde só por texto e avisa. Veja `make logs SERVICE=embedder`.
- Trocar de modelo reindexa tudo aos poucos (256 itens por passada). Desligar (`EMBEDDINGS_MODE=disabled`) apaga os vetores na passada seguinte.
- Modo `provider` (ex.: Gemini): os textos saem do servidor e o uso entra no orçamento da IA. Com o orçamento estourado, nada é enviado.

## Backup e restauração
- **Backup:** `make backup` gera `junin-backup-<UTC>.jbk` (AES-256-GCM, chave `BACKUP_ENCRYPTION_KEY`) e um `.manifest.json` com checksum e contagens.
  - Não inclui sessão do WhatsApp nem `.env`.
  - Retenção: `RETENTION_BACKUPS_DAYS`.
  - Copie os backups para fora do servidor (`docker compose cp api:/backups/<arquivo> .`) e guarde a chave separada.
- **Restaurar:** `make restore FILE=<arquivo>`. O script:
  - pede para digitar `RESTAURAR`;
  - faz um backup de segurança;
  - para os serviços que escrevem;
  - restaura (checksum, migrações, tombstones e contagens);
  - religa tudo.
  Em caso de falha, os serviços ficam parados de propósito e a mensagem explica o próximo passo.
- **Teste periódico:** `make backup-test` exercita backup e restore com a mesma versão do pg_dump da produção.
- Metas do piloto (a medir, não garantidas): RPO 24 h, RTO 4 h.

## Atualização
1. `make backup` e copie o backup para fora.
2. `git pull` (ou receba a nova versão), revise o CHANGELOG e as migrações.
3. Opcional, recomendado: restaure o backup em uma cópia e rode as migrações nela.
4. `make up`. O `migrate` roda antes da API.
5. `make status` e um teste manual rápido no app.

**Rollback:** volte ao commit ou tag anterior e rode `make up`. Se uma migração destrutiva já tiver rodado, restaure o backup do passo 1. Não reverta o banco manualmente.

## Incidente de segurança
1. Desligue integrações suspeitas (`WA_MODE=disabled`, `MCP_ENABLED=false`, revogue os tokens em Ajustes).
2. Rotacione os segredos:
   - novos `SESSION_SECRET` e `CSRF_SECRET` (derrubam as sessões);
   - novo `WA_SERVICE_TOKEN`/`WA_HMAC_KEY`;
   - para `DATA_ENCRYPTION_KEY`, mova a atual para `DATA_ENCRYPTION_KEYS_PREVIOUS` (`versão:chave`) e incremente `DATA_ENCRYPTION_KEY_VERSION`.
3. Revise a auditoria (Ajustes › Privacidade) e os logs, sem copiar conteúdo.
4. Se houver dúvida sobre a integridade, restaure de um backup anterior ao incidente.
5. Registre o ocorrido e as obrigações da LGPD (ver docs/08).

## Exclusão e privacidade
Excluir um contato, revogar o monitoramento ou apagar o conteúdo pela interface gera tombstones, e o restore as reaplica. A exportação de dados fica em Ajustes › Privacidade (exige reautenticação).
