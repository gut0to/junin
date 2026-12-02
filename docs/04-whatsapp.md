# 04 — WhatsApp: coleta autorizada, não oficial e opcional

## Decisão e limites
Não usar API oficial Meta como requisito de v1, conforme solicitação. Avaliar WhatsApp Web.js como adaptador experimental de leitura, usando sessão vinculada explicitamente pelo titular, não scraping oculto. Não garantir estabilidade, histórico completo ou ausência de bloqueios: a automação pode contrariar termos do serviço, mesmo leitura. Ativar somente após revisão de autorização e condições aplicáveis, em conta de teste inicialmente. Nunca tentar contornar detecção, restrição ou bloqueio; se houver restrição, parar e informar. Alternativa de produção sem conector: importação consentida de exportações e registro manual. A preferência por não usar API oficial não autoriza qualquer acesso irregular.

## Interface do adaptador
`start`, `stop`, `logout`, `getStatus`, `onMessage`, `onStatus`. Implementar `ImportAdapter` e `WebAdapter` atrás de interface; `FixtureAdapter` apenas testes/dev. Web.js/LocalAuth com volume privado, usuário não-root, Chromium isolado e versão compatível. QR acessível só ao titular autenticado com reauth, nunca enviado a logs/telemetria; expira e não fica persistido. Não armazenar QR em banco. Não usar funções de envio, leitura marcada, presença, download de histórico indiscriminado ou manipulação de conta. Nenhuma leitura de grupos.

## Eventos e filtros
- Consumir eventos compatíveis com recebidas e enviadas (`message_create` conforme docs; não escutar ambos sem dedupe); usar ID estável, `fromMe` e identificação de chat direto validada pelo adaptador.
- Antes de extrair body ou baixar mídia: tipo inequivocamente individual, contato explicitamente permitido, sessão ativa, não status/broadcast/newsletter/comunidade/grupo, não bloqueado. Descartar tipo desconhecido. Não persistir conteúdo de descartados, nem encaminhar para IA. Defesa duplicada no backend.
- Não assumir sufixos fixos de identificador como única regra: versões podem ter LID/aliases. Não fundir contatos sem confirmação. A lista permitida vem do backend; revogação invalida cache imediatamente ou fail-closed até revalidar.
- Enviar envelope autenticado por rede privada. Dedup pelo ID da origem e conexão. Sucesso só após commit. Em indisponibilidade, spool local cifrado e limitado, TTL e retry; ao estourar limite, avisar lacuna sem logar corpo. Revogação apaga spool do contato.
- Expor heartbeat, last_event_at, desconexão, falha de auth, reconexão com backoff limitado, reautenticação manual. Não reiniciar em loop. Quando offline, mostrar intervalo possivelmente perdido. Reconciliação limitada de conversas permitidas somente se suportada e consentida; não prometer backfill total. Ingestão histórica por importação explicitamente autorizada.

## Áudio e anexos
P1: baixar áudio apenas de contatos autorizados e se opt-in específico, limitar MIME, duração (ex.: 10 min), tamanho (ex.: 15 MB), fila e disco. Validar conteúdo real, não confiar extensão. Transcrição local opcional com faster-whisper; estado pending/processed/failed/disabled, texto tratado como não confiável; não inventar transcrição. Excluir binário após processamento conforme política. Outros anexos: exibir existência sem extrair; leitura de documentos é P2. Sem download de view-once ou mídias que não foram disponibilizadas legitimamente.

## Teste de integração real (manual pelo proprietário)
1. Obter autorização; usar conta secundária; habilitar adaptador e permitir contato de teste.
2. Vincular via QR; enviar texto recebido e enviado, grupo e contato não permitido; apenas dois primeiros aparecem.
3. Desconectar rede, reiniciar, testar persistência, ver estado degradado e reconexão; verificar dedupe e lacunas.
4. Revogar contato, verificar nenhuma ingestão nova, testar logout e exclusão da sessão. Se conta apresentar restrição, desativar.
5. Registrar versão, ambiente e resultados sem capturas com dados reais. Não confundir testes fixture com live.
