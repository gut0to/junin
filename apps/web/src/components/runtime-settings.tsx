"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, XCircle } from "lucide-react";
import { useState } from "react";

import { useReauth } from "@/components/reauth";
import { useToast } from "@/components/toast";
import { Dialog, ErrorState, Field, Loading, StatusBadge } from "@/components/ui";
import { ApiError, api, errorMessage } from "@/lib/api";
import { relativeFromNow } from "@/lib/time";
import type { AiProvider, RuntimeSettings, WaChatList } from "@/lib/types";

export const RUNTIME_KEY = ["settings-runtime"] as const;

type RuntimePatch = Partial<Pick<RuntimeSettings, "whatsapp_enabled" | "ai_provider" | "llm_base_url" | "llm_model" | "mcp_enabled" | "semantic_enabled" | "auto_actions" | "wa_monitor_all_direct">> & {
  llm_api_key?: string;
};

function isCancel(err: unknown) {
  return err instanceof ApiError && err.code === "reauth_cancelled";
}

export function useRuntime() {
  return useQuery({ queryKey: RUNTIME_KEY, queryFn: () => api.get<RuntimeSettings>("/settings/runtime") });
}

/** PATCH with the current version; asks for the password when the server requires it. */
function useSaveRuntime() {
  const qc = useQueryClient();
  const withReauth = useReauth();
  return useMutation({
    mutationFn: async (patch: RuntimePatch) => {
      const current = qc.getQueryData<RuntimeSettings>(RUNTIME_KEY) ?? (await api.get<RuntimeSettings>("/settings/runtime"));
      return withReauth(() => api.patch<RuntimeSettings>("/settings/runtime", { version: current.version, ...patch }));
    },
    onSuccess: (v) => {
      qc.setQueryData(RUNTIME_KEY, v);
      void qc.invalidateQueries({ queryKey: ["integrations"] });
    },
  });
}

// ------------------------------------------------------------------ AI

const PROVIDER_LABEL: Record<AiProvider, string> = {
  rules: "Sem IA (regras)",
  gemini: "Google Gemini",
  xai: "xAI Grok",
  openai: "OpenAI",
  custom: "Outro (compatível com OpenAI)",
};

export function AiSetupCard() {
  const q = useRuntime();
  if (q.isPending) return <Loading />;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => void q.refetch()} />;
  return <AiSetupForm key={q.data.version} initial={q.data} />;
}

type AiTestResult = { ok: boolean; message: string; detail?: string | null; suggestions?: string[] };

function AiSetupForm({ initial }: { initial: RuntimeSettings }) {
  const toast = useToast();
  const withReauth = useReauth();
  const save = useSaveRuntime();
  const [provider, setProvider] = useState<AiProvider>(initial.ai_provider);
  const [model, setModel] = useState(initial.llm_model ?? "");
  const [baseUrl, setBaseUrl] = useState(initial.ai_provider === "custom" ? (initial.llm_base_url ?? "") : "");
  const [key, setKey] = useState("");
  const [result, setResult] = useState<AiTestResult | null>(null);
  const preset = initial.presets.find((p) => p.id === provider);
  const sameProvider = provider === initial.ai_provider;

  const choose = (p: AiProvider) => {
    setProvider(p);
    setResult(null);
    setModel(initial.presets.find((x) => x.id === p)?.model ?? (p === initial.ai_provider ? (initial.llm_model ?? "") : ""));
  };

  const test = useMutation({
    mutationFn: () =>
      withReauth(() =>
        api.post<AiTestResult>("/settings/runtime/test-ai", {
          provider,
          model: model || undefined,
          base_url: provider === "custom" ? baseUrl : undefined,
          api_key: key || undefined,
        }),
      ),
    onSuccess: (r) => setResult(r),
    onError: (err) => !isCancel(err) && setResult({ ok: false, message: errorMessage(err) }),
  });

  const submit = () => {
    const patch: RuntimePatch = { ai_provider: provider };
    if (provider !== "rules") {
      patch.llm_model = model.trim() || null;
      patch.llm_base_url = provider === "custom" ? baseUrl.trim() : null;
      if (key.trim()) patch.llm_api_key = key.trim();
    }
    save.mutate(patch, {
      onSuccess: (v) => {
        setKey("");
        toast(v.llm_active ? "IA ativada." : provider === "rules" ? "Usando regras, sem IA." : "Salvo. Falta a chave de API para ativar.");
      },
      onError: (err) => !isCancel(err) && toast(errorMessage(err), "error"),
    });
  };

  const needsKey = provider !== "rules" && !key.trim() && !(sameProvider && initial.llm_key_set);

  return (
    <section className="card p-4" aria-labelledby="ai-setup-title">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <h2 id="ai-setup-title" className="font-semibold">
          Inteligência artificial
        </h2>
        <StatusBadge status={initial.llm_active ? "provider" : "rules"} label={initial.llm_active ? `Ativa: ${PROVIDER_LABEL[initial.ai_provider]}` : "Regras (sem IA)"} />
      </div>
      <p className="muted mb-3 text-sm">Com IA, o Junin entende frases livres no assistente e nas conversas. Sem IA, funciona com regras mais simples.</p>
      <Field label="Provedor">
        {(id) => (
          <select id={id} className="input" value={provider} onChange={(e) => choose(e.target.value as AiProvider)}>
            {(Object.keys(PROVIDER_LABEL) as AiProvider[]).map((p) => (
              <option key={p} value={p}>
                {PROVIDER_LABEL[p]}
              </option>
            ))}
          </select>
        )}
      </Field>
      {provider !== "rules" ? (
        <>
          {provider === "custom" ? (
            <Field label="Endereço da API" hint="Precisa começar com https:// e aceitar o formato da OpenAI (/chat/completions).">
              {(id) => <input id={id} className="input" inputMode="url" placeholder="https://…/v1" value={baseUrl} onChange={(e) => setBaseUrl(e.target.value)} />}
            </Field>
          ) : null}
          <Field
            label="Chave de API"
            hint={sameProvider && initial.llm_key_set ? "Já existe uma chave salva. Cole outra só se quiser trocar." : "Fica guardada criptografada no servidor e nunca é exibida de novo."}
          >
            {(id) => (
              <input
                id={id}
                type="password"
                autoComplete="off"
                spellCheck={false}
                className="input"
                placeholder={sameProvider && initial.llm_key_set ? "•••••••• (salva)" : "Cole a chave aqui"}
                value={key}
                onChange={(e) => setKey(e.target.value)}
              />
            )}
          </Field>
          {preset ? (
            <p className="mb-3 text-sm">
              Não tem chave?{" "}
              <a className="underline" href={preset.key_url} target="_blank" rel="noreferrer noopener">
                Gerar no site do {preset.label}
              </a>
              {provider === "gemini" ? " (há uma faixa gratuita)." : "."}
            </p>
          ) : null}
          <details className="mb-3">
            <summary className="cursor-pointer text-sm font-medium">Modelo (avançado){model ? `: ${model}` : ""}</summary>
            <div className="mt-2">
              <Field label="Nome do modelo" hint={preset ? `Sugestão: ${preset.model}` : undefined}>
                {(id) => <input id={id} className="input" value={model} onChange={(e) => setModel(e.target.value)} />}
              </Field>
            </div>
          </details>
          <p className="mb-3 rounded-lg bg-[var(--color-warn-soft)] p-3 text-xs text-[var(--color-warn)]">
            Trechos das conversas autorizadas e do assistente são enviados ao provedor escolhido para análise. Confira os termos de uso de dados dele.
          </p>
        </>
      ) : null}
      {result ? (
        <p role="status" className={`mb-3 text-sm font-medium ${result.ok ? "text-[var(--color-brand)]" : "text-[var(--color-urgent)]"}`}>
          {result.ok ? <CheckCircle2 aria-hidden className="mr-1.5 inline h-4 w-4 align-[-3px]" strokeWidth={1.75} /> : <XCircle aria-hidden className="mr-1.5 inline h-4 w-4 align-[-3px]" strokeWidth={1.75} />}
          {result.message}
          {result.detail ? <span className="muted mt-1 block text-xs font-normal">Resposta do provedor: {result.detail}</span> : null}
        </p>
      ) : null}
      {result && !result.ok && result.suggestions?.length ? (
        <div className="mb-3">
          <p className="mb-2 text-sm">Modelos disponíveis para a sua chave. Toque em um para usar e teste de novo:</p>
          <div className="flex flex-wrap gap-2">
            {result.suggestions.map((m) => (
              <button
                key={m}
                type="button"
                className="btn btn-secondary min-h-11 text-xs"
                onClick={() => {
                  setModel(m);
                  setResult(null);
                }}
              >
                {m}
              </button>
            ))}
          </div>
        </div>
      ) : null}
      <div className="flex flex-wrap gap-2">
        {provider !== "rules" ? (
          <button type="button" className="btn btn-secondary" disabled={test.isPending || needsKey || (provider === "custom" && !baseUrl.trim())} onClick={() => test.mutate()}>
            {test.isPending ? "Testando…" : "Testar conexão"}
          </button>
        ) : null}
        <button type="button" className="btn btn-primary" disabled={save.isPending || (provider === "custom" && !baseUrl.trim())} onClick={submit}>
          Salvar
        </button>
      </div>
    </section>
  );
}

// ------------------------------------------------------------------ toggles

function Toggle({ label, hint, checked, disabled, onChange }: { label: string; hint?: string; checked: boolean; disabled?: boolean; onChange: (v: boolean) => void }) {
  return (
    <label className="flex min-h-11 items-start gap-3 py-1 text-sm">
      <input type="checkbox" role="switch" aria-checked={checked} className="mt-0.5 h-5 w-5 shrink-0" checked={checked} disabled={disabled} onChange={(e) => onChange(e.target.checked)} />
      <span className="min-w-0">
        <span className="font-medium">{label}</span>
        {hint ? <span className="muted block text-xs">{hint}</span> : null}
      </span>
    </label>
  );
}

export function AutomationCard() {
  const q = useRuntime();
  const toast = useToast();
  const save = useSaveRuntime();
  if (q.isPending) return <Loading />;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => void q.refetch()} />;
  const v = q.data;
  const set = (patch: RuntimePatch, done: string) =>
    save.mutate(patch, {
      onSuccess: () => toast(done),
      onError: (err) => !isCancel(err) && toast(errorMessage(err), "error"),
    });
  return (
    <section className="card p-4">
      <h2 className="mb-2 font-semibold">Automação e conexões</h2>
      <Toggle
        label="Criar tarefas e lembretes sozinho"
        hint="Quando uma conversa monitorada traz algo que você precisa fazer, com data, o Junin cria a tarefa e um lembrete. Se a data mudar na conversa, ele ajusta. O que você editar não é mais mexido. Nada é enviado no WhatsApp."
        checked={v.auto_actions}
        disabled={save.isPending}
        onChange={(on) => set({ auto_actions: on }, on ? "Ações automáticas ligadas." : "Ações automáticas desligadas.")}
      />
      <Toggle
        label="Conexão com o Grok e outros apps (MCP)"
        hint="Permite que apps com um token seu consultem e criem itens. Gere os tokens abaixo."
        checked={v.mcp_enabled}
        disabled={save.isPending}
        onChange={(on) => set({ mcp_enabled: on }, on ? "MCP ligado." : "MCP desligado.")}
      />
      <Toggle
        label="Busca por significado"
        hint={
          v.semantic_available
            ? v.semantic_external
              ? "Usa um provedor externo: os textos são enviados para gerar a busca."
              : "Roda no próprio servidor, sem enviar nada para fora."
            : "Indisponível: o serviço de busca não foi instalado neste servidor."
        }
        checked={v.semantic_enabled}
        disabled={save.isPending || !v.semantic_available}
        onChange={(on) => set({ semantic_enabled: on }, on ? "Busca por significado ligada." : "Busca por significado desligada.")}
      />
    </section>
  );
}

// ------------------------------------------------------------------ WhatsApp chat picker

/** Which chats the collector reads: every direct chat, or only the ones picked. Groups never. */
export function WaMonitorAllToggle() {
  const q = useRuntime();
  const toast = useToast();
  const save = useSaveRuntime();
  if (!q.data) return null;
  const on = q.data.wa_monitor_all_direct;
  return (
    <Toggle
      label="Monitorar todas as conversas individuais"
      hint={
        on
          ? "Toda conversa individual é acompanhada, inclusive as novas. Grupos nunca. Para deixar alguém de fora, bloqueie ou pare de monitorar o contato em Contatos."
          : "Desligado: só as conversas que você escolher são acompanhadas. Grupos nunca."
      }
      checked={on}
      disabled={save.isPending}
      onChange={(next) =>
        save.mutate(
          { wa_monitor_all_direct: next },
          {
            onSuccess: () => toast(next ? "Monitorando todas as conversas individuais." : "Monitorando só as conversas escolhidas."),
            onError: (err) => !isCancel(err) && toast(errorMessage(err), "error"),
          },
        )
      }
    />
  );
}

export function WaChatPicker({ onClose, connected = false }: { onClose: () => void; connected?: boolean }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [consent, setConsent] = useState(false);
  const [filter, setFilter] = useState("");
  const q = useQuery({
    queryKey: ["wa-chats"],
    queryFn: () => api.get<WaChatList>("/integrations/whatsapp/chats"),
    refetchInterval: (query) => (query.state.data?.status === "ready" ? 30_000 : 4_000),
  });
  const refresh = () => {
    void qc.invalidateQueries({ queryKey: ["wa-chats"] });
    void qc.invalidateQueries({ queryKey: ["contacts"] });
  };
  const monitor = useMutation({
    mutationFn: (chatId: string) => api.post("/integrations/whatsapp/chats/monitor", { chat_id: chatId, confirm: true }),
    onSuccess: () => {
      toast("Conversa monitorada");
      refresh();
    },
    onError: (err) => toast(errorMessage(err), "error"),
  });
  const stop = useMutation({
    mutationFn: (contactId: string) => api.post(`/contacts/${contactId}/revoke`),
    onSuccess: () => {
      toast("Monitoramento parado. O histórico continua até você excluir.");
      refresh();
    },
    onError: (err) => toast(errorMessage(err), "error"),
  });
  const items = (q.data?.items ?? []).filter((c) => c.name.toLowerCase().includes(filter.trim().toLowerCase()));
  return (
    <Dialog open title="Escolher conversas para monitorar" onClose={onClose} wide>
      {connected ? <p className="mb-2 text-sm font-medium text-[var(--color-accent)]">
              <CheckCircle2 aria-hidden className="mr-1.5 inline h-4 w-4 align-[-3px]" strokeWidth={1.75} />
              WhatsApp conectado
            </p> : null}
      <p className="muted mb-3 text-sm">Só as conversas que você marcar são lidas e analisadas. Grupos não aparecem e nunca são coletados. Nada é enviado.</p>
      <label className="mb-3 flex min-h-11 items-start gap-3 rounded-lg bg-[var(--color-warn-soft)] p-3 text-sm">
        <input type="checkbox" className="mt-0.5 h-5 w-5 shrink-0" checked={consent} onChange={(e) => setConsent(e.target.checked)} />
        São contatos profissionais e eu autorizo o Junin a ler essas conversas para criar tarefas, lembretes e alertas.
      </label>
      {q.isPending ? (
        <Loading label="Buscando suas conversas…" />
      ) : q.isError ? (
        <ErrorState error={q.error} onRetry={() => void q.refetch()} />
      ) : q.data.status !== "ready" ? (
        <Loading label={q.data.status === "waiting_connection" ? "Aguardando o WhatsApp conectar…" : "Buscando suas conversas no WhatsApp (pode levar até um minuto)…"} />
      ) : (
        <>
          <Field label="Filtrar por nome">{(id) => <input id={id} className="input" value={filter} onChange={(e) => setFilter(e.target.value)} />}</Field>
          {items.length ? (
            <ul className="max-h-[50vh] divide-y divide-[var(--border)] overflow-y-auto text-sm">
              {items.map((c) => (
                <li key={c.id} className="flex items-center gap-2 py-2">
                  <span className="min-w-0 flex-1">
                    <span className="block truncate font-medium">{c.name}</span>
                    <span className="muted block text-xs">
                      {c.hint ?? ""}
                      {c.hint && c.last_at ? " · " : ""}
                      {c.last_at ? `ativa ${relativeFromNow(c.last_at)}` : ""}
                    </span>
                  </span>
                  {c.monitored && c.contact_id ? (
                    <>
                      <StatusBadge status="ready" label="Monitorando" />
                      <button type="button" className="btn btn-ghost" disabled={stop.isPending} onClick={() => stop.mutate(c.contact_id as string)}>
                        Parar
                      </button>
                    </>
                  ) : (
                    <button type="button" className="btn btn-secondary" disabled={!consent || monitor.isPending} onClick={() => monitor.mutate(c.id)}>
                      Monitorar
                    </button>
                  )}
                </li>
              ))}
            </ul>
          ) : (
            <p className="muted text-sm">Nenhuma conversa encontrada.</p>
          )}
        </>
      )}
      <div className="mt-3 flex justify-end">
        <button type="button" className="btn btn-primary" onClick={onClose}>
          Pronto
        </button>
      </div>
    </Dialog>
  );
}
