"use client";

import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2 } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import QRCode from "qrcode";
import { type FormEvent, Suspense, useEffect, useState } from "react";

import { PushSetup } from "@/components/push-setup";
import { AiSetupCard, AutomationCard, RUNTIME_KEY, WaChatPicker, WaMonitorAllToggle } from "@/components/runtime-settings";
import { useReauth } from "@/components/reauth";
import { useToast } from "@/components/toast";
import { ConfirmDialog, Dialog, ErrorState, Field, LoadMore, Loading, PageHeader, StatusBadge, Tabs } from "@/components/ui";
import { ApiError, api, errorMessage } from "@/lib/api";
import { ME_KEY, useMe, useTz } from "@/lib/auth";
import { TIMEZONES, formatDateTime, relativeFromNow } from "@/lib/time";
import type { AuditPage, Integrations, McpToken, Preferences, WhatsAppStatus } from "@/lib/types";

type Tab = "preferences" | "integrations" | "notifications" | "privacy" | "account" | "diagnostics";
const TABS: { value: Tab; label: string }[] = [
  { value: "preferences", label: "Horários e alertas" },
  { value: "integrations", label: "Integrações" },
  { value: "notifications", label: "Notificações" },
  { value: "privacy", label: "Privacidade" },
  { value: "account", label: "Conta" },
  { value: "diagnostics", label: "Diagnóstico" },
];
const BANDS = [
  { value: "critical", label: "Somente críticos" },
  { value: "high", label: "Alta ou crítica" },
  { value: "moderate", label: "Moderada ou acima" },
  { value: "low", label: "Todos" },
];

function isCancel(err: unknown) {
  return err instanceof ApiError && err.code === "reauth_cancelled";
}

// ------------------------------------------------------------------ preferences

function PreferencesForm() {
  const q = useQuery({ queryKey: ["preferences"], queryFn: () => api.get<Preferences>("/preferences") });
  if (q.isPending) return <Loading />;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => void q.refetch()} />;
  return <PreferencesEditor key={q.data.version} initial={q.data} />;
}

function PreferencesEditor({ initial }: { initial: Preferences }) {
  const toast = useToast();
  const qc = useQueryClient();
  const [form, setForm] = useState<Preferences>(initial);
  const [error, setError] = useState<string | null>(null);

  const save = useMutation({
    mutationFn: (p: Preferences) => {
      const { version, ...data } = p;
      const clean = Object.fromEntries(Object.entries(data).map(([k, v]) => [k, v === "" ? null : v]));
      return api.patch<Preferences>("/preferences", { version, data: clean });
    },
    onSuccess: (p) => {
      qc.setQueryData(["preferences"], p);
      void qc.invalidateQueries({ queryKey: ME_KEY });
      toast("Preferências salvas");
    },
    onError: (err) => setError(err instanceof ApiError && err.status === 409 ? "As preferências mudaram em outro dispositivo. Recarregue a página." : errorMessage(err)),
  });

  const set = <K extends keyof Preferences>(k: K, v: Preferences[K]) => setForm({ ...form, [k]: v });
  const th = form.thresholds ?? { critical: 90, high: 70, moderate: 40, low: 20 };

  const submit = (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    save.mutate(form);
  };

  return (
    <form onSubmit={submit} noValidate className="space-y-4">
      <section className="card p-4">
        <h2 className="mb-3 font-semibold">Fuso e horário silencioso</h2>
        <Field label="Fuso horário">
          {(id) => (
            <select id={id} className="input" value={form.timezone} onChange={(e) => set("timezone", e.target.value)}>
              {[...new Set([form.timezone ?? "America/Sao_Paulo", ...TIMEZONES])].map((z) => (
                <option key={z} value={z}>
                  {z}
                </option>
              ))}
            </select>
          )}
        </Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Silêncio a partir de">{(id) => <input id={id} type="time" className="input" value={form.quiet_start ?? ""} onChange={(e) => set("quiet_start", e.target.value)} />}</Field>
          <Field label="Até">{(id) => <input id={id} type="time" className="input" value={form.quiet_end ?? ""} onChange={(e) => set("quiet_end", e.target.value)} />}</Field>
        </div>
        <p className="muted mb-2 text-xs">No silêncio, push e Grok esperam; o Inbox recebe na hora. Horários iguais desligam o silêncio.</p>
        <label className="flex min-h-11 items-center gap-3 text-sm">
          <input type="checkbox" className="h-5 w-5" checked={Boolean(form.critical_exceptions)} onChange={(e) => set("critical_exceptions", e.target.checked)} />
          Itens críticos podem notificar durante o silêncio
        </label>
      </section>
      <section className="card p-4">
        <h2 className="mb-3 font-semibold">Resumos e lembretes automáticos</h2>
        <div className="grid grid-cols-3 gap-3">
          <Field label="Manhã">{(id) => <input id={id} type="time" className="input" value={form.briefing_morning ?? ""} onChange={(e) => set("briefing_morning", e.target.value || null)} />}</Field>
          <Field label="Meio-dia">{(id) => <input id={id} type="time" className="input" value={form.briefing_midday ?? ""} onChange={(e) => set("briefing_midday", e.target.value || null)} />}</Field>
          <Field label="Fim do dia">{(id) => <input id={id} type="time" className="input" value={form.briefing_evening ?? ""} onChange={(e) => set("briefing_evening", e.target.value || null)} />}</Field>
        </div>
        <p className="muted mb-3 text-xs">Deixe vazio para não receber aquele resumo.</p>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
          <Field label="Aviso antes de reuniões (min)">
            {(id) => <input id={id} type="number" min={0} max={240} className="input" value={form.premeeting_minutes ?? 30} onChange={(e) => set("premeeting_minutes", Number(e.target.value))} />}
          </Field>
          <Field label="Cobrar retorno após (dias úteis)">
            {(id) => <input id={id} type="number" min={1} max={30} className="input" value={form.followup_business_days ?? 3} onChange={(e) => set("followup_business_days", Number(e.target.value))} />}
          </Field>
          <Field label="Intervalo entre alertas iguais (min)">
            {(id) => <input id={id} type="number" min={0} max={1440} className="input" value={form.alert_cooldown_minutes ?? 60} onChange={(e) => set("alert_cooldown_minutes", Number(e.target.value))} />}
          </Field>
        </div>
      </section>
      <section className="card p-4">
        <h2 className="mb-3 font-semibold">Quando notificar fora do Inbox</h2>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <Field label="Push no celular">
            {(id) => (
              <select id={id} className="input" value={form.push_min_band} onChange={(e) => set("push_min_band", e.target.value as Preferences["push_min_band"])}>
                {BANDS.map((b) => (
                  <option key={b.value} value={b.value}>
                    {b.label}
                  </option>
                ))}
              </select>
            )}
          </Field>
          <Field label="Rotina do Grok">
            {(id) => (
              <select id={id} className="input" value={form.grok_min_band} onChange={(e) => set("grok_min_band", e.target.value as Preferences["grok_min_band"])}>
                {BANDS.map((b) => (
                  <option key={b.value} value={b.value}>
                    {b.label}
                  </option>
                ))}
              </select>
            )}
          </Field>
        </div>
        <details className="mt-2">
          <summary className="cursor-pointer text-sm font-medium">Limiares de prioridade (avançado)</summary>
          <div className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-4">
            {(["critical", "high", "moderate", "low"] as const).map((k) => (
              <Field key={k} label={{ critical: "Crítica ≥", high: "Alta ≥", moderate: "Moderada ≥", low: "Baixa ≥" }[k]}>
                {(id) => <input id={id} type="number" min={1} max={100} className="input" value={th[k] ?? 0} onChange={(e) => set("thresholds", { ...th, [k]: Number(e.target.value) })} />}
              </Field>
            ))}
          </div>
        </details>
      </section>
      <section className="card p-4">
        <h2 className="mb-3 font-semibold">Retenção e orçamento de IA</h2>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <Field label="Guardar mensagens por (dias)">
            {(id) => <input id={id} type="number" min={1} max={3650} className="input" value={form.retention_messages_days ?? 90} onChange={(e) => set("retention_messages_days", Number(e.target.value))} />}
          </Field>
          <Field label="Guardar áudios por (horas)">
            {(id) => <input id={id} type="number" min={1} max={720} className="input" value={form.retention_audio_hours ?? 24} onChange={(e) => set("retention_audio_hours", Number(e.target.value))} />}
          </Field>
          <Field label="Limite diário de tokens de IA" hint="Vazio = sem limite próprio (vale o do servidor)">
            {(id) => (
              <input id={id} type="number" min={0} className="input" value={form.ai_daily_token_limit ?? ""} onChange={(e) => set("ai_daily_token_limit", e.target.value === "" ? null : Number(e.target.value))} />
            )}
          </Field>
          <Field label="Limite mensal de custo (US$)" hint="Vazio = sem limite próprio">
            {(id) => (
              <input
                id={id}
                type="number"
                min={0}
                step="0.01"
                className="input"
                value={form.ai_monthly_cost_limit_usd ?? ""}
                onChange={(e) => set("ai_monthly_cost_limit_usd", e.target.value === "" ? null : Number(e.target.value))}
              />
            )}
          </Field>
        </div>
      </section>
      {error ? (
        <p role="alert" className="text-sm font-medium text-[var(--color-urgent)]">
          {error}
        </p>
      ) : null}
      <button type="submit" className="btn btn-primary" disabled={save.isPending}>
        Salvar preferências
      </button>
    </form>
  );
}

// ------------------------------------------------------------------ integrations

function QrView({ onClose }: { onClose: () => void }) {
  const withReauth = useReauth();
  const [dataUrl, setDataUrl] = useState<string | null>(null);
  const [expires, setExpires] = useState(0);
  const [error, setError] = useState<unknown>(null);
  useEffect(() => {
    let stop = false;
    const fetchQr = async () => {
      try {
        const r = await withReauth(() => api.get<{ qr: string; expires_in_s: number }>("/integrations/whatsapp/qr"));
        const url = await QRCode.toDataURL(r.qr, { margin: 1, width: 280, errorCorrectionLevel: "L" });
        if (!stop) {
          setDataUrl(url);
          setExpires(r.expires_in_s);
          setError(null);
        }
      } catch (err) {
        // Right after "Conectar" the collector is still opening WhatsApp Web: keep waiting, not an error.
        if (!stop) setError(err instanceof ApiError && err.code === "qr_unavailable" ? null : err);
      }
    };
    void fetchQr();
    const id = window.setInterval(() => void fetchQr(), 5_000);
    return () => {
      stop = true;
      window.clearInterval(id);
      setDataUrl(null);
    };
  }, [withReauth]);
  return (
    <Dialog open title="Vincular WhatsApp" onClose={onClose}>
      <ol className="mb-3 list-decimal space-y-1 pl-5 text-sm">
        <li>No celular da conta autorizada, abra o WhatsApp → Aparelhos conectados → Conectar um aparelho.</li>
        <li>Aponte a câmera para o código. Ele expira e é renovado automaticamente.</li>
        <li>Não tire print nem compartilhe este código.</li>
      </ol>
      {dataUrl ? (
        <div className="flex flex-col items-center gap-2">
          <img src={dataUrl} alt="Código QR para vincular o WhatsApp" width={280} height={280} className="rounded-lg bg-white p-2" />
          <p className="muted text-xs">Expira em cerca de {expires}s</p>
        </div>
      ) : error ? (
        <ErrorState error={error} />
      ) : (
        <Loading label="Abrindo o WhatsApp Web e gerando o código (até 1 minuto)…" />
      )}
    </Dialog>
  );
}

function WhatsAppCard({ wa }: { wa: WhatsAppStatus }) {
  const tz = useTz();
  const qc = useQueryClient();
  const toast = useToast();
  const withReauth = useReauth();
  const [terms, setTerms] = useState(false);
  const [auto, setAuto] = useState(true);
  const [all, setAll] = useState(true);
  const [showQr, setShowQr] = useState(false);
  const [showChats, setShowChats] = useState(false);
  const [confirmLogout, setConfirmLogout] = useState(false);
  const act = useMutation({
    mutationFn: (path: "start" | "stop" | "logout") =>
      withReauth(() => api.post<WhatsAppStatus>(`/integrations/whatsapp/${path}`, path === "start" ? { confirm_terms: terms, ...(linked ? {} : { auto_actions: auto, monitor_all_direct: all }) } : {})),
    onSuccess: (_r, path) => {
      setConfirmLogout(false);
      if (path === "start" && !linked) setShowQr(true);
      toast(path === "start" ? (linked ? "Coleta retomada." : "Gerando o QR…") : path === "stop" ? "Coleta pausada." : "WhatsApp desvinculado.");
      void qc.invalidateQueries({ queryKey: ["integrations"] });
      void qc.invalidateQueries({ queryKey: RUNTIME_KEY });
    },
    onError: (err) => {
      setConfirmLogout(false);
      if (!isCancel(err)) toast(errorMessage(err), "error");
    },
  });
  const linked = wa.mode === "web" && Boolean(wa.consent_at);
  // Once the phone scans the code, the QR gives way to picking chats (unless every direct chat is monitored).
  const justConnected = showQr && wa.status === "ready";
  const monitorAll = wa.monitor_all_direct === true;
  return (
    <section className="card p-4">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-semibold">WhatsApp</h2>
        <StatusBadge status={wa.status} />
      </div>
      {wa.detail ? <p className="muted mb-2 text-sm">{wa.detail}</p> : null}
      {wa.available === false ? (
        <p className="text-sm">
          Enquanto isso, use a{" "}
          <Link className="underline" href="/settings/import">
            importação de conversas exportadas
          </Link>
          .
        </p>
      ) : !linked ? (
        <>
          <p className="mb-2 text-sm">Conecte seu WhatsApp lendo um QR, como no WhatsApp Web. Ele fica conectado e o Junin acompanha suas conversas individuais.</p>
          <p className="mb-2 rounded-lg bg-[var(--color-warn-soft)] p-3 text-sm text-[var(--color-warn)]">
            Integração não oficial: use apenas na sua própria conta. Pode violar os termos do WhatsApp e a conta pode ser restringida. Grupos são descartados e nada é enviado.
          </p>
          <label className="mb-1 flex min-h-11 items-start gap-3 text-sm">
            <input type="checkbox" className="mt-1 h-5 w-5" checked={all} onChange={(e) => setAll(e.target.checked)} />
            <span>
              Monitorar todas as conversas individuais (grupos nunca)
              <span className="muted block text-xs">Desmarque para escolher as conversas uma a uma depois de conectar.</span>
            </span>
          </label>
          <label className="mb-1 flex min-h-11 items-start gap-3 text-sm">
            <input type="checkbox" className="mt-1 h-5 w-5" checked={auto} onChange={(e) => setAuto(e.target.checked)} />
            Criar tarefas e lembretes automaticamente a partir das conversas
          </label>
          <label className="mb-3 flex min-h-11 items-start gap-3 text-sm">
            <input type="checkbox" className="mt-1 h-5 w-5" checked={terms} onChange={(e) => setTerms(e.target.checked)} />
            Sou o titular desta conta, autorizo a coleta e estou ciente dos riscos e termos.
          </label>
          <button type="button" className="btn btn-primary" disabled={!terms || act.isPending} onClick={() => act.mutate("start")}>
            Conectar WhatsApp
          </button>
        </>
      ) : (
        <>
          <ul className="muted mb-3 space-y-0.5 text-xs">
            {wa.heartbeat_at ? <li>Último sinal do coletor: {relativeFromNow(wa.heartbeat_at)}</li> : null}
            {wa.last_event_at ? <li>Última mensagem recebida: {formatDateTime(wa.last_event_at, tz)}</li> : null}
            {wa.gap_started_at && (!wa.gap_ended_at || !wa.heartbeat_at || Date.parse(wa.heartbeat_at) - Date.parse(wa.gap_ended_at) < 86_400_000) ? (
              <li className="text-[var(--color-warn)]">
                Possível lacuna de coleta desde {formatDateTime(wa.gap_started_at, tz)}
                {wa.gap_ended_at ? ` até ${formatDateTime(wa.gap_ended_at, tz)}` : ""}
              </li>
            ) : null}
            {wa.last_error_code ? <li>Último erro: {wa.last_error_code}</li> : null}
            <li>Tarefas e lembretes automáticos: {wa.auto_actions ? "ligados" : "desligados"} (mude em Automação, acima)</li>
          </ul>
          <div className="mb-3">
            <WaMonitorAllToggle />
          </div>
          <div className="flex flex-wrap gap-2">
            {wa.qr_available || wa.status === "awaiting_qr" ? (
              <button type="button" className="btn btn-primary" onClick={() => setShowQr(true)}>
                Mostrar QR
              </button>
            ) : null}
            {wa.status === "ready" && !monitorAll ? (
              <button type="button" className="btn btn-primary" onClick={() => setShowChats(true)}>
                Escolher conversas
              </button>
            ) : null}
            {wa.desired_state === "running" ? (
              <button type="button" className="btn btn-secondary" disabled={act.isPending} onClick={() => act.mutate("stop")}>
                Pausar coleta
              </button>
            ) : (
              <button type="button" className="btn btn-secondary" disabled={act.isPending} onClick={() => act.mutate("start")}>
                Retomar coleta
              </button>
            )}
            <button type="button" className="btn btn-ghost text-[var(--color-urgent)]" onClick={() => setConfirmLogout(true)}>
              Desvincular
            </button>
          </div>
        </>
      )}
      {showQr && !justConnected ? <QrView onClose={() => setShowQr(false)} /> : null}
      {justConnected && monitorAll ? (
        <p role="status" className="mt-3 rounded-lg border border-[var(--color-brand)] p-3 text-sm font-medium text-[var(--color-brand)]">
          <CheckCircle2 aria-hidden className="mr-2 inline h-4 w-4 align-[-3px]" strokeWidth={1.75} />
          WhatsApp conectado. Todas as conversas individuais estão sendo acompanhadas.
        </p>
      ) : null}
      {(showChats && !monitorAll) || (justConnected && !monitorAll) ? (
        <WaChatPicker
          connected={justConnected}
          onClose={() => {
            setShowQr(false);
            setShowChats(false);
          }}
        />
      ) : null}
      <ConfirmDialog
        open={confirmLogout}
        title="Desvincular WhatsApp?"
        message="O coletor encerra a sessão e apaga as credenciais locais. Para voltar, será preciso ler um novo QR. Mensagens já coletadas continuam até você excluí-las."
        confirmLabel="Desvincular"
        danger
        busy={act.isPending}
        onConfirm={() => {
          setTerms(true);
          act.mutate("logout");
        }}
        onClose={() => setConfirmLogout(false)}
      />
    </section>
  );
}

function McpTokens({ endpoint, enabled }: { endpoint: string | null; enabled: boolean }) {
  const tz = useTz();
  const qc = useQueryClient();
  const toast = useToast();
  const withReauth = useReauth();
  const [name, setName] = useState("Grok");
  const [scope, setScope] = useState<"read" | "write">("read");
  const [created, setCreated] = useState<string | null>(null);
  const [revoking, setRevoking] = useState<McpToken | null>(null);
  const tokens = useQuery({ queryKey: ["mcp-tokens"], queryFn: () => api.get<McpToken[]>("/integrations/mcp/tokens") });
  const create = useMutation({
    mutationFn: () => withReauth(() => api.post<{ token: string }>("/integrations/mcp/tokens", { name: name.trim(), scope })),
    onSuccess: (r) => {
      setCreated(r.token);
      void qc.invalidateQueries({ queryKey: ["mcp-tokens"] });
      void qc.invalidateQueries({ queryKey: ["integrations"] });
    },
    onError: (err) => !isCancel(err) && toast(errorMessage(err), "error"),
  });
  const revoke = useMutation({
    mutationFn: (id: string) => api.del(`/integrations/mcp/tokens/${id}`),
    onSuccess: () => {
      setRevoking(null);
      toast("Token revogado");
      void qc.invalidateQueries({ queryKey: ["mcp-tokens"] });
    },
    onError: (err) => toast(errorMessage(err), "error"),
  });
  return (
    <section className="card p-4">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-semibold">Grok Bot (MCP)</h2>
        <StatusBadge status={enabled ? "configured" : "disabled"} label={enabled ? "Servidor MCP ativo" : "MCP desativado"} />
      </div>
      {endpoint ? (
        <p className="mb-2 text-sm">
          Endereço: <code className="break-all">{endpoint}</code>
        </p>
      ) : (
        <p className="muted mb-2 text-sm">Ligue “Conexão com o Grok e outros apps (MCP)” em Automação, acima.</p>
      )}
      <p className="muted mb-3 text-xs">
        Token de leitura consulta resumo, alertas, agenda e tarefas. Token de escrita também cria tarefas, notas e lembretes explícitos. Nenhum token envia mensagens, paga ou exporta dados.
      </p>
      <form
        className="mb-3 grid grid-cols-1 gap-2 sm:grid-cols-[minmax(0,1fr)_auto_auto]"
        onSubmit={(e) => {
          e.preventDefault();
          if (name.trim()) create.mutate();
        }}
      >
        <label htmlFor="tok-name" className="sr-only">
          Nome do token
        </label>
        <input id="tok-name" className="input" value={name} maxLength={80} onChange={(e) => setName(e.target.value)} />
        <label htmlFor="tok-scope" className="sr-only">
          Permissão
        </label>
        <select id="tok-scope" className="input" value={scope} onChange={(e) => setScope(e.target.value as "read" | "write")}>
          <option value="read">Somente leitura</option>
          <option value="write">Leitura e escrita</option>
        </select>
        <button type="submit" className="btn btn-primary" disabled={!enabled || !name.trim() || create.isPending}>
          Gerar token
        </button>
      </form>
      {created ? (
        <div className="mb-3 rounded-lg border border-[var(--color-accent)] p-3 text-sm">
          <p className="mb-1 font-semibold">Copie agora: este token não será exibido de novo.</p>
          <code className="block break-all rounded bg-black/5 p-2 dark:bg-white/10">{created}</code>
          <div className="mt-2 flex gap-2">
            <button
              type="button"
              className="btn btn-secondary"
              onClick={() =>
                void navigator.clipboard.writeText(created).then(
                  () => toast("Copiado"),
                  () => toast("Não foi possível copiar; selecione e copie manualmente", "error"),
                )
              }
            >
              Copiar
            </button>
            <button type="button" className="btn btn-ghost" onClick={() => setCreated(null)}>
              Já copiei
            </button>
          </div>
        </div>
      ) : null}
      {tokens.isPending ? (
        <Loading />
      ) : tokens.isError ? (
        <ErrorState error={tokens.error} onRetry={() => void tokens.refetch()} />
      ) : tokens.data.length ? (
        <ul className="divide-y divide-[var(--border)] text-sm">
          {tokens.data.map((t) => (
            <li key={t.id} className="flex flex-wrap items-center gap-2 py-2">
              <span className="min-w-0 flex-1">
                {t.name} <span className="chip">{t.scope === "write" ? "escrita" : "leitura"}</span>
                <span className="muted block text-xs">
                  Criado {formatDateTime(t.created_at, tz)} · {t.last_used_at ? `usado ${relativeFromNow(t.last_used_at)}` : "nunca usado"}
                  {t.revoked_at ? ` · revogado ${formatDateTime(t.revoked_at, tz)}` : ""}
                </span>
              </span>
              {!t.revoked_at ? (
                <button type="button" className="btn btn-ghost text-[var(--color-urgent)]" onClick={() => setRevoking(t)}>
                  Revogar
                </button>
              ) : null}
            </li>
          ))}
        </ul>
      ) : (
        <p className="muted text-sm">Nenhum token criado.</p>
      )}
      <ConfirmDialog
        open={Boolean(revoking)}
        title="Revogar token?"
        message={`O acesso “${revoking?.name ?? ""}” para de funcionar imediatamente.`}
        confirmLabel="Revogar"
        danger
        busy={revoke.isPending}
        onConfirm={() => revoking && revoke.mutate(revoking.id)}
        onClose={() => setRevoking(null)}
      />
    </section>
  );
}

function IntegrationsTab() {
  const q = useQuery({ queryKey: ["integrations"], queryFn: () => api.get<Integrations>("/integrations"), refetchInterval: 10_000 });
  if (q.isPending) return <Loading />;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => void q.refetch()} />;
  const d = q.data;
  return (
    <div className="space-y-4">
      <WhatsAppCard wa={d.whatsapp} />
      <AiSetupCard />
      {d.ai.engine === "provider" ? (
        <ul className="muted -mt-2 space-y-0.5 px-1 text-xs">
          <li>
            IA hoje ({d.ai.model ?? "modelo"}): {d.ai.tokens_today} tokens · US$ {d.ai.cost_today_usd.toFixed(4)} · {d.ai.errors_today} erro(s)
          </li>
          {d.ai.circuit_open ? <li className="text-[var(--color-warn)]">Provedor instável: usando regras temporariamente.</li> : null}
          {!d.ai.budget_ok ? <li className="text-[var(--color-warn)]">Orçamento atingido ({d.ai.budget_reason}): usando regras até renovar.</li> : null}
        </ul>
      ) : null}
      <AutomationCard />
      <section className="card p-4">
        <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
          <h2 className="font-semibold">Transcrição de áudio</h2>
          <StatusBadge status={d.transcriber.configured && d.transcriber.audio_enabled ? "configured" : "disabled"} label={d.transcriber.configured && d.transcriber.audio_enabled ? "Ativa" : "Desativada"} />
        </div>
        <p className="muted text-sm">Áudios só são transcritos para contatos com opt-in de áudio, e o arquivo é apagado após o período de retenção.</p>
      </section>
      <section className="card p-4">
        <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
          <h2 className="font-semibold">Busca por significado</h2>
          <StatusBadge status={d.semantic_search.mode === "disabled" ? "disabled" : "configured"} label={d.semantic_search.mode === "disabled" ? "Desativada" : "Ativa"} />
        </div>
        <p className="text-sm">
          {d.semantic_search.mode === "disabled"
            ? (d.semantic_search.detail ?? "Busca semântica desligada: a busca usa só o texto.")
            : `${d.semantic_search.external ? "Provedor externo" : "Modelo local, sem envio para fora do servidor"}: ${d.semantic_search.model ?? "modelo não informado"} · ${d.semantic_search.indexed} item(ns) indexado(s).`}
        </p>
        {d.semantic_search.external ? (
          <p className="mt-1 text-xs text-[var(--color-warn)]">Textos de tarefas, notas e mensagens autorizadas são enviados ao provedor para gerar a busca. Confira os termos de uso de dados do provedor.</p>
        ) : null}
      </section>
      <section className="card p-4">
        <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
          <h2 className="font-semibold">Rotina do Grok (webhook)</h2>
          <StatusBadge status={d.grok_webhook.configured ? "configured" : "disabled"} />
        </div>
        <p className="muted text-sm">{d.grok_webhook.note}</p>
        {d.grok_webhook.last_status ? (
          <p className="muted mt-1 text-xs">
            Último envio: {d.grok_webhook.last_status}
            {d.grok_webhook.last_error_code ? ` (${d.grok_webhook.last_error_code})` : ""} · falhas em 7 dias: {d.grok_webhook.failed_7d}
          </p>
        ) : null}
      </section>
      <McpTokens endpoint={d.mcp.endpoint} enabled={d.mcp.enabled} />
      <section className="card p-4">
        <h2 className="mb-1 font-semibold">Importação</h2>
        <p className="muted mb-2 text-sm">Traga tarefas, notas, eventos e lembretes (CSV, JSON, TXT) ou uma conversa exportada do WhatsApp.</p>
        <Link href="/settings/import" className="btn btn-secondary">
          Abrir importação
        </Link>
      </section>
    </div>
  );
}

// ------------------------------------------------------------------ privacy

function AuditLog() {
  const tz = useTz();
  const q = useInfiniteQuery({
    queryKey: ["audit"],
    queryFn: ({ pageParam }) => api.get<AuditPage>("/audit", { cursor: pageParam, limit: 30 }),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (last) => last.next_cursor ?? undefined,
  });
  if (q.isPending) return <Loading />;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => void q.refetch()} />;
  const items = q.data.pages.flatMap((p) => p.items);
  return (
    <>
      <ul className="divide-y divide-[var(--border)] text-sm">
        {items.map((a) => (
          <li key={a.id} className="flex flex-wrap gap-2 py-1.5">
            <span className="muted w-36 shrink-0 text-xs">{formatDateTime(a.created_at, tz)}</span>
            <code className="text-xs">{a.action}</code>
            <span className="muted text-xs">{a.actor}</span>
            {a.outcome !== "ok" ? <span className="chip text-[var(--color-urgent)]">{a.outcome}</span> : null}
          </li>
        ))}
      </ul>
      <LoadMore hasMore={Boolean(q.hasNextPage)} loading={q.isFetchingNextPage} onClick={() => void q.fetchNextPage()} />
    </>
  );
}

function PrivacyTab() {
  const toast = useToast();
  const qc = useQueryClient();
  const withReauth = useReauth();
  const [confirmText, setConfirmText] = useState("");
  const [deleting, setDeleting] = useState(false);
  const [busy, setBusy] = useState(false);

  const exportData = async () => {
    setBusy(true);
    try {
      const data = await withReauth(() => api.get<unknown>("/privacy/export"));
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `junin-export-${new Date().toISOString().slice(0, 10)}.json`;
      a.click();
      URL.revokeObjectURL(url);
      toast("Exportação gerada. Guarde o arquivo em local seguro.");
    } catch (err) {
      if (!isCancel(err)) toast(errorMessage(err), "error");
    } finally {
      setBusy(false);
    }
  };

  const del = useMutation({
    mutationFn: () => withReauth(() => api.post("/privacy/delete", { scope: "all_content", confirm_text: confirmText })),
    onSuccess: () => {
      setDeleting(false);
      setConfirmText("");
      void qc.invalidateQueries();
      toast("Todo o conteúdo foi excluído. Seu login continua ativo.");
    },
    onError: (err) => !isCancel(err) && toast(errorMessage(err), "error"),
  });

  return (
    <div className="space-y-4">
      <section className="card p-4">
        <h2 className="mb-1 font-semibold">Exportar meus dados</h2>
        <p className="muted mb-3 text-sm">Arquivo JSON com tarefas, notas, agenda, lembretes, contatos, mensagens autorizadas e pendências. Pede sua senha.</p>
        <button type="button" className="btn btn-secondary" disabled={busy} onClick={() => void exportData()}>
          Exportar (JSON)
        </button>
      </section>
      <section className="card p-4">
        <h2 className="mb-1 font-semibold">Contatos e revogação</h2>
        <p className="muted mb-3 text-sm">Para parar de monitorar ou apagar os dados de uma pessoa, abra o contato e use Revogar ou Excluir.</p>
        <Link href="/contacts" className="btn btn-secondary">
          Ir para Contatos
        </Link>
      </section>
      <section className="card border-[var(--color-urgent)] p-4">
        <h2 className="mb-1 font-semibold text-[var(--color-urgent)]">Excluir todo o conteúdo</h2>
        <p className="muted mb-3 text-sm">Apaga tarefas, notas, agenda, contatos, mensagens, alertas e importações. Mantém seu login e o registro de auditoria (sem conteúdo).</p>
        <button type="button" className="btn btn-danger" onClick={() => setDeleting(true)}>
          Excluir tudo…
        </button>
      </section>
      <section className="card p-4">
        <h2 className="mb-2 font-semibold">Registro de auditoria</h2>
        <AuditLog />
      </section>
      <Dialog open={deleting} title="Excluir todo o conteúdo?" onClose={() => setDeleting(false)}>
        <p className="mb-3 text-sm">Esta ação não pode ser desfeita. Digite EXCLUIR para confirmar.</p>
        <Field label="Confirmação">{(id) => <input id={id} className="input" value={confirmText} onChange={(e) => setConfirmText(e.target.value)} autoComplete="off" />}</Field>
        <div className="flex justify-end gap-2">
          <button type="button" className="btn btn-secondary" onClick={() => setDeleting(false)}>
            Cancelar
          </button>
          <button type="button" className="btn btn-danger" disabled={confirmText !== "EXCLUIR" || del.isPending} onClick={() => del.mutate()}>
            Excluir tudo
          </button>
        </div>
      </Dialog>
    </div>
  );
}

// ------------------------------------------------------------------ account

function AccountTab() {
  const me = useMe();
  const toast = useToast();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [repeat, setRepeat] = useState("");
  const [error, setError] = useState<string | null>(null);
  const change = useMutation({
    mutationFn: () => {
      if (next.length < 12) throw new Error("A nova senha precisa ter pelo menos 12 caracteres.");
      if (next !== repeat) throw new Error("As senhas novas não conferem.");
      return api.post("/auth/change-password", { current_password: current, new_password: next });
    },
    onSuccess: () => {
      setCurrent("");
      setNext("");
      setRepeat("");
      toast("Senha alterada. Outras sessões foram encerradas.");
    },
    onError: (err) => setError(errorMessage(err)),
  });
  return (
    <div className="space-y-4">
      <section className="card p-4 text-sm">
        <h2 className="mb-2 font-semibold">Conta</h2>
        <p>
          {me.display_name} · {me.email}
        </p>
        <p className="muted text-xs">Sessão válida até {formatDateTime(me.session_expires_at, me.timezone)}</p>
      </section>
      <form
        className="card p-4"
        noValidate
        onSubmit={(e) => {
          e.preventDefault();
          setError(null);
          change.mutate();
        }}
      >
        <h2 className="mb-3 font-semibold">Trocar senha</h2>
        <Field label="Senha atual">{(id) => <input id={id} type="password" autoComplete="current-password" className="input" value={current} onChange={(e) => setCurrent(e.target.value)} />}</Field>
        <Field label="Nova senha" hint="Mínimo de 12 caracteres.">
          {(id) => <input id={id} type="password" autoComplete="new-password" className="input" value={next} onChange={(e) => setNext(e.target.value)} />}
        </Field>
        <Field label="Repita a nova senha">{(id) => <input id={id} type="password" autoComplete="new-password" className="input" value={repeat} onChange={(e) => setRepeat(e.target.value)} />}</Field>
        {error ? (
          <p role="alert" className="mb-3 text-sm font-medium text-[var(--color-urgent)]">
            {error}
          </p>
        ) : null}
        <button type="submit" className="btn btn-primary" disabled={!current || !next || change.isPending}>
          Trocar senha
        </button>
      </form>
    </div>
  );
}

// ------------------------------------------------------------------ diagnostics

function DiagnosticsTab() {
  const tz = useTz();
  const q = useQuery({ queryKey: ["integrations"], queryFn: () => api.get<Integrations>("/integrations"), refetchInterval: 10_000 });
  const health = useQuery({
    queryKey: ["health"],
    queryFn: async () => {
      const r = await fetch("/health/ready", { cache: "no-store" });
      return (await r.json()) as { status: string; checks: Record<string, string> };
    },
    refetchInterval: 15_000,
  });
  if (q.isPending) return <Loading />;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => void q.refetch()} />;
  const d = q.data;
  const job = (label: string, j: Integrations["scheduler"]) => (
    <li className="flex flex-wrap items-center justify-between gap-2">
      <span>{label}</span>
      {j ? (
        <span className="flex items-center gap-2 text-xs">
          <span className="muted">{j.last_finished_at ? relativeFromNow(j.last_finished_at) : "nunca"}</span>
          <StatusBadge status={j.last_status === "ok" ? "ok" : j.last_status ? "error" : "pending"} label={j.last_status ?? "sem execução"} />
        </span>
      ) : (
        <StatusBadge status="pending" label="Sem registro" />
      )}
    </li>
  );
  return (
    <div className="space-y-4">
      <section className="card p-4">
        <h2 className="mb-2 font-semibold">Serviços</h2>
        <ul className="space-y-2 text-sm">
          <li className="flex flex-wrap items-center justify-between gap-2">
            API e banco
            {health.data ? <StatusBadge status={health.data.status === "ok" ? "ok" : "error"} label={Object.entries(health.data.checks).map(([k, v]) => `${k}: ${v}`).join(" · ")} /> : <Loading />}
          </li>
          {job("Agendador (lembretes e resumos)", d.scheduler)}
          {job("Despachante (fila de eventos)", d.dispatcher)}
          <li className="flex flex-wrap items-center justify-between gap-2">
            Fila de processamento
            <span className="text-xs">
              {d.outbox.pending} pendente(s){d.outbox.oldest_age_s ? ` · mais antigo há ${Math.round(d.outbox.oldest_age_s / 60)} min` : ""} · {d.outbox.dead} com falha definitiva
            </span>
          </li>
          <li className="flex flex-wrap items-center justify-between gap-2">
            Falhas de entrega (7 dias)
            <span className="text-xs">
              push {d.push.failed_7d} · Grok {d.grok_webhook.failed_7d}
            </span>
          </li>
          <li className="flex flex-wrap items-center justify-between gap-2">
            WhatsApp
            <span className="flex items-center gap-2 text-xs">
              {d.whatsapp.heartbeat_at ? <span className="muted">sinal {formatDateTime(d.whatsapp.heartbeat_at, tz)}</span> : null}
              <StatusBadge status={d.whatsapp.status} />
            </span>
          </li>
        </ul>
        <p className="muted mt-3 text-xs">Ausência de mensagens recentes não significa que houve perda; uma integração opcional degradada não afeta tarefas, agenda e notas.</p>
      </section>
    </div>
  );
}

// ------------------------------------------------------------------ page

function SettingsInner() {
  const params = useSearchParams();
  const router = useRouter();
  const initial = (params.get("tab") as Tab | null) ?? "preferences";
  const [tab, setTab] = useState<Tab>(TABS.some((t) => t.value === initial) ? initial : "preferences");
  return (
    <>
      <PageHeader title="Ajustes" />
      <Tabs
        label="Seções de ajustes"
        value={tab}
        onChange={(t) => {
          setTab(t);
          router.replace(`/settings?tab=${t}`, { scroll: false });
        }}
        options={TABS}
      />
      {tab === "preferences" ? <PreferencesForm /> : null}
      {tab === "integrations" ? <IntegrationsTab /> : null}
      {tab === "notifications" ? (
        <section className="card p-4">
          <h2 className="mb-3 font-semibold">Notificações push neste dispositivo</h2>
          <PushSetup />
        </section>
      ) : null}
      {tab === "privacy" ? <PrivacyTab /> : null}
      {tab === "account" ? <AccountTab /> : null}
      {tab === "diagnostics" ? <DiagnosticsTab /> : null}
    </>
  );
}

export default function SettingsPage() {
  return (
    <Suspense fallback={<Loading />}>
      <SettingsInner />
    </Suspense>
  );
}
