# 03 — Dados e API

## Modelo relacional mínimo
Todas as entidades de negócio têm UUID, workspace_id, created_at, updated_at UTC; FK e índices compostos garantem isolamento, inclusive relacionamentos. Usuário único inicial, sem cadastro público. Não armazenar conteúdo em logs. Use migrations, constraints, paginação por cursor e transações. Campos opcionais explicitamente nullable.

| Entidade | Campos e invariantes principais |
|---|---|
| users, workspaces, memberships, sessions | email normalizado único, password_hash Argon2id, timezone, role owner; sessão opaca hashed, expires_at, revoked_at; workspace determinado no servidor |
| contacts, contact_aliases | display_name, source, external_ref protegido, allowed, blocked_at, professional, timezone; unique workspace/source/external_ref; nunca fundir apenas por nome |
| connections | source, status disabled/awaiting_qr/connecting/ready/degraded/disconnected/error, heartbeat_at, last_event_at, last_error_code, config sem segredo, consent_at |
| messages | source, connection_id, external_id, contact_id, direction incoming/outgoing, occurred_at, received_at, kind, body cifrado, reply_to_external_id, deleted_at, import_batch_id; unique(workspace, connection, external_id), índice por contato/tempo; sem grupo |
| media | message_id, MIME, size, private object key, checksum, transcription_status, transcript cifrado, retention_at |
| projects | name, description, status, tags; N:N contatos; status active/paused/done/archived |
| task_lists | name, color, icon, sort_order |
| tasks | list_id, title, description, contact_id/project_id, origin manual/import/inferred, priority, status open/in_progress/done/cancelled, due_at ou due_date, timezone, recurrence_rule, completed_at, version; checklist items ordenados; source links |
| notes | title, body, tags, pinned, deleted_at, contact_id/project_id, version; revision history limitado |
| calendar_events | title, start_at/end_at ou start_date/end_date exclusive, timezone, all_day, recurrence_rule, location, status tentative/confirmed/cancelled, source links; validar fim>início; conflitos não bloqueiam manualmente |
| reminders | subject, task_id/event_id nullable, schedule, timezone, recurrence, status active/paused/cancelled, channels, next_run_at; occurrences unique(reminder_id, scheduled_at), snooze separado |
| obligations | topic, actor owner/contact/unknown, kind, status proposed/open/waiting/resolution_suggested/resolved/dismissed, due_at/date, contact/project, confidence, last_evidence_at, revision, user_override |
| evidence | entity_type/id ou junction tables com FK, message_id/note_id, excerpt mínimo ou referência, source_timestamp; evidência tem workspace e política de retenção |
| analyses | window_id, prompt_version, model_id, input_hash, result JSON validado, state pending/running/success/failed/skipped, tokens, error_code, attempt_count; unique(window_id,input_hash,prompt_version) |
| alerts | obligation_id, dedupe_key, priority, title, summary, state unread/read/snoozed/resolved/archived, snooze_until, count, last_event_at; partial unique alert ativo por chave |
| memory_facts | entity_ref, fact, source, confidence, observed_at, expires_at, status inferred/confirmed/rejected, user_override; apagar junto com evidência quando aplicável |
| feedback | entity_id, type irrelevant/incorrect/important/corrected, user correction, timestamp |
| notifications, deliveries, subscriptions | event_id, recipient, channel in_app/web_push/grok, status pending/accepted/failed/dead, attempt, next_retry_at, provider_ref; unique event/channel/destination; subscriptions endpoint + keys protegidos |
| outbox, job_runs | type, entity_id, idempotency_key, state, lease_until, attempts, next_retry_at, last_error_code |
| import_batches, import_rows | source, hash, status, mapping, counts, row index/error code, applied entity refs; preview separado; evitar cópia de conteúdo em relatório |
| audit_events, preferences, usage_daily | actor, action, entity IDs, outcome, timestamp; sem secrets/body; limites, quiet hours, retention; tokens/cost agregados |

Timestamps de dia inteiro e vencimento sem hora são tipos DATE distintos de UTC; nunca inventar 00:00 como prazo crítico. Recorrências: RRULE subset DAILY/WEEKLY/MONTHLY, INTERVAL, BYDAY quando aplicável, COUNT/UNTIL exclusivos; documentar semântica de editar ocorrência/série e exceções. Mês sem dia correspondente: pular, informar. Conclusão de tarefa recorrente gera próxima ocorrência idempotente; não duplicar com scheduler.

## REST `/api/v1`
Contratos OpenAPI gerados pelo FastAPI, cliente TS tipado gerado ou validado no CI. Erros application/problem+json: type, title, status, code, detail seguro, request_id; 401/403/404/409/422/429/503 coerentes. Listas `{items,next_cursor}`; limite padrão 30 máximo 100; PATCH com `version` para evitar sobrescrita concorrente. ID de workspace nunca concede acesso. Rotas internas não acessíveis pela UI pública.

| Método/caminho | Finalidade |
|---|---|
| POST /auth/login, /auth/logout; GET /auth/me; POST /auth/change-password | sessão, CSRF e rate limit |
| GET/PATCH /preferences | timezone, horários, orçamento, retenção |
| GET /dashboard; GET /briefings?date= | hoje, pendências, resumos baseados em dados |
| GET/POST /contacts; GET/PATCH/DELETE /contacts/{id}; POST /contacts/{id}/allow; POST /contacts/{id}/revoke | consentimento, cadastro, remoção |
| GET /contacts/{id}/messages; GET /messages/{id} | evidência somente permitida |
| GET/POST /projects, /lists, /tasks, /notes, /events, /reminders | listagem e criação |
| GET/PATCH/DELETE /{resource}/{id} | CRUD consistente; exclusão conforme retenção |
| POST /tasks/{id}/complete; /tasks/{id}/reopen | transições explícitas |
| POST /reminders/{id}/snooze; /reminders/{id}/pause; /reminders/{id}/resume | agendamento |
| GET /alerts; GET /alerts/{id}; POST /alerts/{id}/read, /snooze, /resolve, /archive, /feedback | inbox |
| GET /obligations; POST /obligations/{id}/confirm, /reject, /resolve | revisão de inferências |
| GET /search?q=&types=; GET /memory; PATCH /memory/{id}; DELETE /memory/{id} | pesquisa e correções |
| POST /imports/preview; POST /imports/{id}/commit; GET /imports/{id}; POST /imports/{id}/rollback | importação segura |
| GET /integrations; POST /integrations/whatsapp/start, /stop, /logout; GET /integrations/whatsapp/qr | administração autorizada; QR efêmero, no-store |
| POST /push/subscriptions; DELETE /push/subscriptions/{id}; POST /push/test | push real |
| GET /notifications; POST /notifications/{id}/read | histórico e estado |
| POST /chat/messages; GET /chat/sessions/{id}; POST /chat/actions/{id}/confirm | chat com tools server-side |
| GET /privacy/export; POST /privacy/delete; GET /audit | exportação/exclusão com reauth |
| POST /internal/ingest/messages; POST /internal/collector/heartbeat | token de serviço + HMAC/timestamp/nonce, rede privada |
| GET /health/live; GET /health/ready | saúde sem segredos; readiness por dependências essenciais |

`contracts/message-envelope.schema.json` é contrato canônico de ingestão. `contracts/analysis.schema.json` é contrato canônico do classificador. Validar schemas também server-side; nunca confiar em actor, timestamps, IDs ou confiança enviados pelo LLM. Usar idempotency-key em criação via MCP, importação e eventos. API não expõe segredos, QR ou dados excluídos em listagens.

## Auth
Sessão opaca em cookie HttpOnly Secure SameSite=Lax/Strict conforme fluxo; produção HTTPS, CSRF token para mutações, Origin/Host allowlist, rotação ao login, expiração configurada, logout revoga. Credenciais iniciais via comando interativo `create-owner`, sem senha default. MCP usa credencial separada revogável com escopo e workspace fixo; service token nunca é token de usuário. Token armazenado hashed quando aplicável. Rate limiting em login, search, chat, imports, MCP e ingestão. Testes de IDOR e CSRF obrigatórios.
