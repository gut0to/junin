# 10 — Infraestrutura e operação

## Docker Compose
Serviços: proxy (Caddy), web, api, postgres, redis, worker, beat, dispatcher/reconciler (pode ser worker periódico desde que recuperação não dependa exclusivamente de fila indisponível), wa-collector profile `whatsapp`, transcriber profile `audio`. Migrations como job único antes de API; healthchecks e readiness, restart policies, graceful shutdown, volumes nomeados, redes privadas. Apenas proxy portas 80/443 externas; em dev localhost. Serviços não-root e limites de memória/CPU quando suportados. Postgres/Redis sem portas públicas. Redis persistência opcional, banco/outbox é durável. Segredos gerados via setup script, arquivo chmod 600. Sem senha padrão em produção. HTTPS real para MCP/PWA push, hostname definido pelo usuário.

## Comandos que o Claude deve implementar e validar
```bash
make setup              # gera env local seguro, não sobrescreve existente
make up                 # compose build/up + migrações
make create-owner       # interativo, sem senha no CLI/log
make seed-demo          # apenas dev/test, dados fictícios opt-in
make check              # lint/typecheck/unit/integration/build
make e2e                # ambiente isolado
make status             # health e serviços
make logs               # logs sem conteúdo privado
make backup             # dump cifrado + manifesto/checksum
make restore            # requer destino seguro e confirmação
make down               # sem apagar volumes por padrão
```
Também documentar equivalentes Docker Compose para Windows/PowerShell e Linux; não exigir Make no Windows. README com pré-requisitos, portas, URLs, passo a passo, configuração sem IA/WhatsApp, habilitação opcional, CI, troubleshooting. `.env.example` completo sem credenciais reais (ver contracts/env.example). Secrets obrigatórios validados no boot em production; test mode proibido em produção.

## Ambiente piloto
Estimativa inicial, dimensionar por medição: VPS Linux 2–4 vCPU / 4–8 GB RAM para núcleo + Chromium; transcrição CPU pode exigir mais RAM/CPU ou host separado. Não contratar infraestrutura sem autorização. Alternativa: computador local ligado 24/7 e acesso remoto por VPN/HTTPS apropriado; PWA e scheduler dependem do backend, não da tela do navegador. Evitar expor via túnel público sem autenticação. Domínio próprio e TLS recomendado. Custos de LLM, VPS, Grok Bot e storage variam; budget configurável, dashboard de uso, não prometer custo fixo.

## Backup, restore, monitoramento
Dump PostgreSQL consistente, mídia permitida e configuração não secreta, manifesto de versão, checksum, cifragem com chave fora do arquivo, retenção e destino privado. Não copiar sessão WA por padrão; reautenticar. Guardar chaves de recuperação separadamente; restore em banco limpo isolado, verificar checksum, migrações, contagens, integridade e tombstones antes de servir. Backup diário configurável, teste restore periódico. RPO alvo 24h/RTO alvo 4h no piloto, medir, não garantir.

Health: API liveness/readiness; worker heartbeat, queue depth, outbox age, failed jobs, scheduler last tick, WA last_event/heartbeat, LLM error rate/cost, push/webhook status e disco. Não considerar integração opcional degradada como falha total do core. Exibir diagnóstico para titular; alerta de falta de ingestão não significa que houve mensagem perdida. Logs rotacionados, métricas sem conteúdo, admin retry seguro com idempotência.

## Runbook
- WA desconectado: mostrar status, verificar rede/versão, reauth pelo titular; se restrição, parar, não contornar.
- Redis indisponível: conservar outbox, recuperar broker, reconciliar; verificar idade e DLQ.
- LLM indisponível: circuit breaker, regras conservadoras, reprocessamento autorizado sem duplicar.
- Push/Grok falha: inbox continua; revisar permissão/token; retentativa limitada; não vazar payload.
- Atualização: backup, testar migração em cópia, build com pins, deploy, health, rollback documentado (não reverter DB destrutivamente sem plano).
- Incidente de segurança: docs/08; rotacionar chaves, desativar integração, auditar e restaurar seguro.
