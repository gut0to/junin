# Checklist do piloto e validações externas pendentes

Estas validações exigem conta, aparelho ou domínio reais e **não foram executadas** no desenvolvimento. Registre o resultado de cada uma (data, versão, ambiente) **sem** capturas que contenham dados reais.

## Ambiente
- [ ] Servidor: VPS Linux com 2–4 vCPU e 4–8 GB, ou computador ligado 24/7. Com coletor + transcrição, prefira 4 vCPU e 8 GB. Meça o uso real.
- [ ] Domínio com DNS apontando para o servidor; portas 80/443 liberadas. Em seguida, `make setup DOMAIN=…`, `make up` e `make create-owner`.
- [ ] HTTPS válido no navegador; `https://DOMINIO/health/ready` responde `ok`.
- [ ] Cópia de `DATA_ENCRYPTION_KEY` e `BACKUP_ENCRYPTION_KEY` guardada fora do servidor.
- [ ] Backup diário agendado (cron: `docker compose exec -T api junin backup`), cópia externa e um restore de teste feito.

## Uso básico (sem integrações)
- [ ] Onboarding, tarefas, agenda, notas e lembretes no iPhone instalado na Tela de Início e no desktop.
- [ ] Importação do Mindlist (CSV) com prévia e confirmação.
- [ ] Importação de uma conversa exportada do WhatsApp, de contato autorizado.

## Push (iPhone real)
- [ ] VAPID configurado; app instalado; permissão concedida em Ajustes › Notificações.
- [ ] Notificação de teste recebida; lembrete recebido com o app fechado; clique abre a tela certa.

## WhatsApp Web (experimental; ver ADR-002)
Use **conta secundária** e siga docs/04. Os passos:
- [ ] Autorização do titular registrada; `WA_MODE=web`, perfil `whatsapp`, QR lido.
- [ ] Teste de conversas:
  - texto recebido e enviado de contato autorizado → aparece;
  - grupo e contato não autorizado → **não** aparecem.
- [ ] Teste de falhas:
  - queda de rede → estado degradado e lacuna reportada;
  - reconexão sem duplicar mensagens.
- [ ] Revogação de contato → nada novo entra; logout apaga a sessão.
- [ ] Qualquer restrição na conta → desligar e registrar.

## Busca por significado
- [ ] Perfil `semantic` ativo (modo local). O status em Ajustes mostra os itens indexados.
- [ ] Buscas reais por sinônimos ("pagar boleto" → "quitar fatura"): anotar acertos e resultados irrelevantes; ajustar `MARGIN`/`MIN_SCORE` se preciso.
- [ ] Opcional: o modelo maior `paraphrase-multilingual-mpnet-base-v2` (≈1 GB) se a qualidade do pequeno não bastar.
- [ ] Gemini só depois de conferir os termos de uso de dados do plano escolhido.

## IA e Grok Bot
- [ ] LLM: chave e modelo configurados; alertas mostram fonte "IA"; limite de orçamento respeitado; com o provedor fora, voltam as regras.
- [ ] MCP: token gerado, Grok Bot conectado a `https://DOMINIO/mcp`, leitura funcionando, escrita só com escopo `write`.
- [ ] Webhook de rotina: recebido pelo Bot só com IDs; o Bot busca o contexto via MCP.

## Aceite
- [ ] Rodar por 1–2 semanas: medir alertas úteis e falsos positivos (feedback na inbox), custo de IA, uso de disco e RAM.
- [ ] Ajustar horários, quiet hours, retenção e orçamento com o titular.
- [ ] Release `v0.1.0` só depois do aceite real do proprietário.
