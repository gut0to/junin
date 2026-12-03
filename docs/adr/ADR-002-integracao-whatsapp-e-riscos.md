# ADR-002 — Integração WhatsApp: importação autorizada por padrão, coletor Web experimental e opcional

- **Status:** aceito (v0.1.0-rc.1). A validação com conta real está **pendente**.
- **Data:** 2026-12-03

## Contexto
O pedido exclui a API oficial da Meta como requisito da v1. A automação do WhatsApp Web não é oficial e pode contrariar os termos do serviço, mesmo sendo só leitura. A conta pode sofrer restrição, e não há garantia de estabilidade nem de histórico completo.

## Decisão
1. **`WA_MODE=disabled` é o padrão.**
   - `import` habilita só a importação de exportações feitas pelo titular, com prévia e confirmação. É o caminho recomendado para produção.
   - `web` habilita o coletor experimental `apps/wa-collector` (perfil `whatsapp` do compose), que só sobe se o operador ativar explicitamente.
2. **Vínculo explícito pelo titular.**
   - Ao iniciar, o titular confirma ciência dos termos e riscos, com reautenticação recente.
   - O QR vai do coletor para a API e só é exibido ao titular autenticado.
   - Expira em 60 s; **fica só na memória do processo da API**, nunca em banco, log ou disco.
   - Por isso a API roda com **1 worker** (ver ADR-007). Com mais processos, o QR seria postado em um e lido em outro.
3. **Somente leitura e minimização.**
   - O adaptador não usa funções de envio, marcar como lido, presença nem download de histórico.
   - Ouve apenas `message_create` (recebidas e enviadas), com deduplicação por ID.
4. **Filtro antes do conteúdo.**
   - Grupos, status, broadcast, newsletter e tipos desconhecidos são descartados usando só metadados.
   - Contatos fora da lista autorizada também são descartados, antes de ler o texto ou baixar mídia.
   - Chats por LID são mapeados para o telefone que o titular autorizou (`getContactLidAndPhone`). Sem mapeamento, a mensagem é descartada.
   - O backend repete todas as checagens.
5. **Falha fechada.**
   - Se a lista autorizada não for renovada dentro de `WA_CONFIG_MAX_AGE_SECONDS`, nada é coletado e a lacuna é reportada.
   - Revogar um contato apaga o spool dele.
6. **Transporte e durabilidade.**
   - Cada requisição interna leva token de serviço, HMAC-SHA256 (timestamp, nonce, método, caminho e hash do corpo) e proteção anti-replay.
   - Com a API indisponível, as mensagens vão para um spool local cifrado (AES-256-GCM), limitado e com TTL. Quando estoura, a lacuna é registrada.
7. **Reconexão.**
   - Backoff limitado (`WA_MAX_RECONNECTS`). Depois disso, o coletor espera ação do titular.
   - Falha de autenticação ou desvinculação pelo celular **não** gera novas tentativas.
   - Nunca se tenta contornar restrição, detecção ou bloqueio.
8. **Áudio.**
   - Só com opt-in por contato e `WA_AUDIO_ENABLED`.
   - Limites de MIME, tamanho e duração; nunca mídia de visualização única.
   - Transcrição local e offline (perfil `audio`).

## Alternativas consideradas
- **API oficial (Cloud API):** fora do escopo pedido. Continua sendo o caminho se o titular quiser estabilidade contratual.
- **Baileys ou outras libs de protocolo:** mesmo risco de termos, com mais superfície e sem navegador isolado. Rejeitada.
- **Coleta de grupos ou backfill completo:** proibido pelos requisitos.

## Consequências e riscos
- O coletor depende de mudanças no WhatsApp Web (versão registrada no heartbeat: `adapter_version`).
- O Chromium roda com `--no-sandbox` **dentro do container**, porque o seccomp padrão do Docker bloqueia user namespaces. A fronteira de isolamento é o container: não-root, sem capabilities, rootfs somente leitura e sem portas publicadas.
- O teste real com conta secundária, seguindo `docs/04`, fica **pendente** com o proprietário.

## Reversibilidade
Alta. Basta `WA_MODE=disabled` e remover o perfil. O logout pela interface apaga a sessão local e o spool.
