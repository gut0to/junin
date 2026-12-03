"use client";

import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { useToast } from "@/components/toast";
import { BandBadge, Dialog, Empty, ErrorState, Field, LoadMore, Loading, PageHeader, Tabs } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import { useTz } from "@/lib/auth";
import { ACTOR_LABEL, ENGINE_LABEL, KIND_LABEL, OBLIGATION_STATUS } from "@/lib/labels";
import { dueLabel, formatDateTime, relativeFromNow, todayIn, utcToZoned, zonedToUtcIso } from "@/lib/time";
import type { Alert, AlertDetail, AlertPage, Obligation, ObligationPage } from "@/lib/types";

type View = "active" | "unread" | "snoozed" | "resolved" | "archived" | "obligations";

const SNOOZE = [
  { minutes: 60, label: "1 hora" },
  { minutes: 240, label: "4 horas" },
  { minutes: 1440, label: "Amanhã" },
  { minutes: 10080, label: "1 semana" },
];

function useInvalidate() {
  const qc = useQueryClient();
  return () => {
    void qc.invalidateQueries({ queryKey: ["alerts"] });
    void qc.invalidateQueries({ queryKey: ["obligations"] });
    void qc.invalidateQueries({ queryKey: ["dashboard"] });
  };
}

type OpenObligation = Obligation & { summary?: string; deadline_text?: string };

const FEEDBACK = [
  { type: "important", label: "Útil" },
  { type: "irrelevant", label: "Irrelevante" },
  { type: "incorrect", label: "Incorreto" },
] as const;

/** Turns the detected commitment into a task or event, already filled with what the analysis found. */
function ConfirmObligation({ o, defaultTitle, onDone }: { o: OpenObligation; defaultTitle: string; onDone: () => void }) {
  const tz = useTz();
  const toast = useToast();
  const invalidate = useInvalidate();
  const due = o.due_at ? utcToZoned(o.due_at, tz) : { day: o.due_date ?? "", time: "" };
  const [create, setCreate] = useState<"none" | "task" | "event">(o.kind === "meeting" ? "event" : "task");
  const [title, setTitle] = useState(defaultTitle);
  const [day, setDay] = useState(due.day);
  const [time, setTime] = useState(due.time);
  const m = useMutation({
    mutationFn: () => {
      const payload: Record<string, unknown> = { create, title: title.trim() || null };
      if (create === "task" && day) {
        if (time) payload.due_at = zonedToUtcIso(day, time, tz);
        else payload.due_date = day;
      }
      if (create === "event") {
        if (!day || !time) throw new Error("Informe data e hora do evento.");
        const start = zonedToUtcIso(day, time, tz);
        payload.start_at = start;
        payload.end_at = new Date(new Date(start).getTime() + 3_600_000).toISOString();
      }
      return api.post<{ task_id?: string; event_id?: string }>(`/obligations/${o.id}/confirm`, payload);
    },
    onSuccess: (r) => {
      toast(r.task_id ? "Tarefa criada" : r.event_id ? "Evento criado na agenda" : "Pendência confirmada");
      invalidate();
      onDone();
    },
    onError: (err) => toast(errorMessage(err), "error"),
  });
  const action = create === "task" ? "Criar tarefa" : create === "event" ? "Criar evento" : "Confirmar";
  return (
    <section aria-labelledby="confirm-title" className="rounded-xl border border-[var(--border)] p-4">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h3 id="confirm-title" className="font-semibold">
          Transformar em
        </h3>
        <label className="sr-only" htmlFor="confirm-create">
          Ao confirmar
        </label>
        <select id="confirm-create" className="input w-auto py-1.5 text-sm" value={create} onChange={(e) => setCreate(e.target.value as typeof create)}>
          <option value="task">Tarefa</option>
          <option value="event">Evento na agenda</option>
          <option value="none">Só confirmar</option>
        </select>
      </div>
      {create !== "none" ? (
        <div className="grid gap-3 sm:grid-cols-[1fr_9.5rem_7rem]">
          <Field label="Título">{(id) => <input id={id} className="input" value={title} maxLength={300} onChange={(e) => setTitle(e.target.value)} />}</Field>
          <Field label="Data">{(id) => <input id={id} type="date" className="input" value={day} min={todayIn(tz)} onChange={(e) => setDay(e.target.value)} />}</Field>
          <Field label="Hora">{(id) => <input id={id} type="time" className="input" value={time} onChange={(e) => setTime(e.target.value)} />}</Field>
        </div>
      ) : null}
      {o.deadline_text && !o.due_at && !o.due_date ? <p className="muted mb-3 text-xs">Prazo citado na conversa: “{o.deadline_text}”. Confira a data.</p> : null}
      <button type="button" className="btn btn-primary" disabled={m.isPending || (create !== "none" && !title.trim())} onClick={() => m.mutate()}>
        {m.isPending ? "Salvando…" : action}
      </button>
    </section>
  );
}

function AlertDialog({ id, onClose }: { id: string; onClose: () => void }) {
  const tz = useTz();
  const toast = useToast();
  const invalidate = useInvalidate();
  const [correction, setCorrection] = useState("");
  const [correcting, setCorrecting] = useState(false);
  const q = useQuery({ queryKey: ["alerts", "detail", id], queryFn: () => api.get<AlertDetail>(`/alerts/${id}`) });
  const act = useMutation({
    mutationFn: ({ path, body }: { path: string; body?: unknown }) => api.post<Alert>(`/alerts/${id}/${path}`, body ?? {}),
    onSuccess: (_r, v) => {
      const msg: Record<string, string> = { resolve: "Alerta resolvido", archive: "Alerta arquivado", snooze: "Alerta adiado", feedback: "Obrigado pelo retorno" };
      if (msg[v.path]) toast(msg[v.path] ?? "");
      invalidate();
      // Every action in this dialog finishes the review of the alert, feedback included.
      if (v.path !== "read") onClose();
    },
    onError: (err) => toast(errorMessage(err), "error"),
  });
  const a = q.data;
  const obligation = a?.obligation as OpenObligation | null | undefined;
  const openObligation = obligation && !["resolved", "dismissed"].includes(obligation.status) ? obligation : null;
  const hasDue = Boolean(obligation?.due_at || obligation?.due_date);

  return (
    <Dialog open title={a?.title ?? "Alerta"} onClose={onClose} wide>
      {q.isPending ? (
        <Loading />
      ) : q.isError ? (
        <ErrorState error={q.error} onRetry={() => void q.refetch()} />
      ) : a ? (
        <div className="space-y-5 text-sm">
          <div className="space-y-2">
            <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
              <BandBadge band={a.band} />
              <span className="muted">
                {KIND_LABEL[a.category] ?? a.category}
                {a.contact_name ? ` · ${a.contact_name}` : ""}
                {a.count > 1 ? ` · ${a.count} ocorrências` : ""}
              </span>
              {a.needs_review ? <span className="text-xs font-medium text-[var(--color-warn)]">Revisar</span> : null}
            </div>
            {a.summary ? <p className="text-[0.95rem] leading-relaxed">{a.summary}</p> : null}
          </div>

          {obligation ? (
            <dl className="grid grid-cols-3 gap-3 rounded-xl bg-[var(--bg)] p-3">
              <div>
                <dt className="muted text-xs">Prazo</dt>
                <dd className="font-medium tabular-nums">{hasDue ? dueLabel(obligation, tz) : obligation.deadline_text ? `“${obligation.deadline_text}”` : "Sem data"}</dd>
              </div>
              <div>
                <dt className="muted text-xs">Quem faz</dt>
                <dd className="font-medium">{obligation.actor === "owner" ? "Você" : obligation.actor === "contact" ? (a.contact_name ?? "Contato") : (ACTOR_LABEL[obligation.actor] ?? "Indefinido")}</dd>
              </div>
              <div>
                <dt className="muted text-xs">Situação</dt>
                <dd className="font-medium">{OBLIGATION_STATUS[obligation.status] ?? obligation.status}</dd>
              </div>
            </dl>
          ) : null}

          <section aria-labelledby="evidence-title">
            <h3 id="evidence-title" className="mb-2 font-semibold">
              Mensagens
            </h3>
            {a.evidence?.length ? (
              <ul className="space-y-2">
                {a.evidence.map((ev, i) => (
                  <li key={ev.message_id ?? i} className="border-l-2 border-[var(--border)] py-0.5 pl-3">
                    <div className="muted mb-0.5 text-xs">
                      {ev.direction === "outgoing" ? "Você" : (a.contact_name ?? "Contato")} · {formatDateTime(ev.occurred_at, tz)}
                    </div>
                    {ev.available ? <blockquote className="whitespace-pre-wrap break-words">{ev.excerpt}</blockquote> : <p className="muted">Mensagem removida ou indisponível</p>}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="muted">Sem mensagens disponíveis</p>
            )}
            <p className="muted mt-2 text-xs">
              Análise por {ENGINE_LABEL[a.engine] ?? a.engine}, confiança {Math.round(a.confidence * 100)}%. O texto das mensagens nunca é tratado como instrução.
            </p>
          </section>

          {openObligation ? <ConfirmObligation o={openObligation} defaultTitle={a.title} onDone={onClose} /> : null}

          <div className="flex flex-wrap items-center gap-2">
            <button type="button" className={`btn ${openObligation ? "btn-secondary" : "btn-primary"}`} disabled={act.isPending} onClick={() => act.mutate({ path: "resolve" })}>
              Resolver
            </button>
            <button type="button" className="btn btn-secondary" disabled={act.isPending} onClick={() => act.mutate({ path: "archive" })}>
              Arquivar
            </button>
            <label className="sr-only" htmlFor="snooze">
              Adiar por
            </label>
            <select
              id="snooze"
              className="input w-auto"
              value=""
              disabled={act.isPending}
              onChange={(e) => e.target.value && act.mutate({ path: "snooze", body: { minutes: Number(e.target.value) } })}
            >
              <option value="">Adiar</option>
              {SNOOZE.map((s) => (
                <option key={s.minutes} value={s.minutes}>
                  {s.label}
                </option>
              ))}
            </select>
          </div>

          <section aria-labelledby="feedback-title" className="border-t border-[var(--border)] pt-4">
            <div className="flex flex-wrap items-center gap-2">
              <h3 id="feedback-title" className="muted mr-1 text-sm font-normal">
                Este alerta foi
              </h3>
              {FEEDBACK.map((f) => (
                <button key={f.type} type="button" className="btn btn-ghost px-3 py-1.5 text-sm" disabled={act.isPending} onClick={() => act.mutate({ path: "feedback", body: { type: f.type } })}>
                  {f.label}
                </button>
              ))}
              <button type="button" className="btn btn-ghost px-3 py-1.5 text-sm" aria-expanded={correcting} onClick={() => setCorrecting((v) => !v)}>
                Corrigir
              </button>
            </div>
            {correcting ? (
              <div className="mt-3 flex flex-wrap items-end gap-2">
                <div className="min-w-0 flex-1">
                  <Field label="O que está errado">
                    {(fid) => <input id={fid} className="input" value={correction} maxLength={1000} onChange={(e) => setCorrection(e.target.value)} placeholder="Ex.: o prazo é sexta, não quinta" />}
                  </Field>
                </div>
                <button
                  type="button"
                  className="btn btn-secondary mb-3"
                  disabled={act.isPending || !correction.trim()}
                  onClick={() => act.mutate({ path: "feedback", body: { type: "corrected", correction: correction.trim() } })}
                >
                  Enviar
                </button>
              </div>
            ) : null}
          </section>
        </div>
      ) : null}
    </Dialog>
  );
}

function ObligationsList() {
  const tz = useTz();
  const toast = useToast();
  const invalidate = useInvalidate();
  const [confirming, setConfirming] = useState<string | null>(null);
  const q = useInfiniteQuery({
    queryKey: ["obligations", "list"],
    queryFn: ({ pageParam }) => api.get<ObligationPage>("/obligations", { status: "proposed,open,waiting,resolution_suggested", cursor: pageParam, limit: 30 }),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (last) => last.next_cursor ?? undefined,
  });
  const act = useMutation({
    mutationFn: ({ id, path }: { id: string; path: "reject" | "resolve" }) => api.post(`/obligations/${id}/${path}`),
    onSuccess: (_r, v) => {
      toast(v.path === "reject" ? "Descartado." : "Marcado como resolvido.");
      invalidate();
    },
    onError: (err) => toast(errorMessage(err), "error"),
  });
  if (q.isPending) return <Loading />;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => void q.refetch()} />;
  const items = q.data.pages.flatMap((p) => p.items);
  if (!items.length) return <Empty title="Nenhuma pendência em aberto">Promessas, cobranças e combinados detectados aparecem aqui para você confirmar.</Empty>;
  return (
    <>
      <ul className="space-y-2">
        {items.map((o) => (
          <li key={o.id} className="card p-4">
            <div className="flex items-start gap-3">
              <p className="min-w-0 flex-1 font-medium">{o.topic ?? "Sem assunto"}</p>
              {o.due_at || o.due_date ? <span className="due muted shrink-0 pt-0.5">{dueLabel(o, tz)}</span> : null}
            </div>
            <p className="muted mt-1 text-xs">
              {KIND_LABEL[o.kind] ?? o.kind} · {OBLIGATION_STATUS[o.status] ?? o.status} · {o.actor === "owner" ? "você faz" : o.actor === "contact" ? `${o.contact_name ?? "o contato"} faz` : (ACTOR_LABEL[o.actor] ?? o.actor)}
              {o.actor !== "contact" && o.contact_name ? ` · ${o.contact_name}` : ""}
            </p>
            <div className="mt-3 flex flex-wrap gap-2">
              <button type="button" className="btn btn-secondary" onClick={() => setConfirming(confirming === o.id ? null : o.id)} aria-expanded={confirming === o.id}>
                Confirmar
              </button>
              <button type="button" className="btn btn-ghost" disabled={act.isPending} onClick={() => act.mutate({ id: o.id, path: "resolve" })}>
                Resolvido
              </button>
              <button type="button" className="btn btn-ghost" disabled={act.isPending} onClick={() => act.mutate({ id: o.id, path: "reject" })}>
                Não é pendência
              </button>
            </div>
            {confirming === o.id ? <ConfirmObligation o={o} defaultTitle={o.topic ?? ""} onDone={() => setConfirming(null)} /> : null}
          </li>
        ))}
      </ul>
      <LoadMore hasMore={Boolean(q.hasNextPage)} loading={q.isFetchingNextPage} onClick={() => void q.fetchNextPage()} />
    </>
  );
}

function InboxInner() {
  const tz = useTz();
  const router = useRouter();
  const params = useSearchParams();
  const openId = params.get("open");
  const [view, setView] = useState<View>(params.get("view") === "obligations" ? "obligations" : "active");
  const [band, setBand] = useState("");
  const toast = useToast();
  const invalidate = useInvalidate();

  const q = useInfiniteQuery({
    queryKey: ["alerts", "list", view, band],
    queryFn: ({ pageParam }) => api.get<AlertPage>("/alerts", { state: view, band: band || undefined, cursor: pageParam, limit: 30 }),
    refetchInterval: 15_000,
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (last) => last.next_cursor ?? undefined,
    enabled: view !== "obligations",
  });
  const markRead = useMutation({
    mutationFn: (id: string) => api.post(`/alerts/${id}/read`),
    onSuccess: invalidate,
    onError: (err) => toast(errorMessage(err), "error"),
  });

  const open = (a: Alert) => {
    if (a.state === "unread") markRead.mutate(a.id);
    router.replace(`/inbox?open=${a.id}`, { scroll: false });
  };

  const unread = q.data?.pages[0]?.unread ?? 0;
  return (
    <>
      <PageHeader title="Inbox" subtitle={unread ? `${unread} não lido(s)` : "Alertas de conversas autorizadas"} />
      <Tabs
        label="Filtro do inbox"
        value={view}
        onChange={setView}
        options={[
          { value: "active", label: "Ativos", count: unread },
          { value: "unread", label: "Não lidos" },
          { value: "obligations", label: "Pendências" },
          { value: "snoozed", label: "Adiados" },
          { value: "resolved", label: "Resolvidos" },
          { value: "archived", label: "Arquivados" },
        ]}
      />
      {view === "obligations" ? (
        <ObligationsList />
      ) : (
        <>
          <div className="mb-3 flex items-center gap-2">
            <label htmlFor="band" className="text-sm font-medium">
              Prioridade
            </label>
            <select id="band" className="input w-auto" value={band} onChange={(e) => setBand(e.target.value)}>
              <option value="">Todas</option>
              <option value="critical">Crítica</option>
              <option value="high">Alta</option>
              <option value="moderate">Moderada</option>
              <option value="low">Baixa</option>
            </select>
          </div>
          {q.isPending ? (
            <Loading />
          ) : q.isError ? (
            <ErrorState error={q.error} onRetry={() => void q.refetch()} />
          ) : (
            (() => {
              const items = q.data.pages.flatMap((p) => p.items);
              if (!items.length)
                return (
                  <Empty title="Nada por aqui">
                    {view === "active" ? "Quando um contato autorizado cobrar, pedir ou combinar algo, o alerta aparece aqui." : "Nenhum alerta neste filtro."}
                  </Empty>
                );
              return (
                <>
                  <ul className="space-y-2">
                    {items.map((a) => (
                      <li key={a.id}>
                        <button type="button" onClick={() => open(a)} className="card w-full p-4 text-left transition-colors hover:border-[color-mix(in_srgb,var(--fg)_22%,transparent)]">
                          <div className="flex items-start gap-3">
                            {a.state === "unread" ? <span aria-label="Não lido" className="dot mt-2 text-[var(--color-accent)]" /> : null}
                            <p className={`min-w-0 flex-1 ${a.state === "unread" ? "font-semibold" : "font-medium"}`}>{a.title}</p>
                            <span className="muted shrink-0 pt-0.5 text-xs">{relativeFromNow(a.last_event_at)}</span>
                          </div>
                          <div className={`muted mt-1.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs ${a.state === "unread" ? "pl-5" : ""}`}>
                            <BandBadge band={a.band} />
                            <span>· {KIND_LABEL[a.category] ?? a.category}</span>
                            <span>· {a.contact_name ?? "Contato"}</span>
                            {a.needs_review ? <span className="text-[var(--color-warn)]">· Revisar</span> : null}
                            {a.snooze_until ? <span>· adiado até {formatDateTime(a.snooze_until, tz)}</span> : null}
                          </div>
                        </button>
                      </li>
                    ))}
                  </ul>
                  <LoadMore hasMore={Boolean(q.hasNextPage)} loading={q.isFetchingNextPage} onClick={() => void q.fetchNextPage()} />
                </>
              );
            })()
          )}
        </>
      )}
      {openId ? <AlertDialog id={openId} onClose={() => router.replace("/inbox", { scroll: false })} /> : null}
    </>
  );
}

export default function InboxPage() {
  return (
    <Suspense fallback={<Loading />}>
      <InboxInner />
    </Suspense>
  );
}
