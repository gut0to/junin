"use client";

import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { useToast } from "@/components/toast";
import { BandBadge, Dialog, Empty, ErrorState, Field, LoadMore, Loading, PageHeader, Tabs } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import { useTz } from "@/lib/auth";
import { ACTOR_LABEL, ENGINE_LABEL, KIND_LABEL, OBLIGATION_STATUS } from "@/lib/labels";
import { dueLabel, formatDateTime, relativeFromNow, todayIn, zonedToUtcIso } from "@/lib/time";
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

function ConfirmObligation({ o, onDone }: { o: { id: string; topic?: unknown; kind?: unknown; status?: unknown }; onDone: () => void }) {
  const tz = useTz();
  const toast = useToast();
  const invalidate = useInvalidate();
  const [create, setCreate] = useState<"none" | "task" | "event">(o.kind === "meeting" ? "event" : "task");
  const [title, setTitle] = useState(typeof o.topic === "string" ? o.topic : "");
  const [day, setDay] = useState("");
  const [time, setTime] = useState("");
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
      toast(r.task_id ? "Confirmado e tarefa criada." : r.event_id ? "Confirmado e evento criado." : "Confirmado.");
      invalidate();
      onDone();
    },
    onError: (err) => toast(errorMessage(err), "error"),
  });
  return (
    <div className="mt-3 rounded-lg border border-[var(--border)] p-3">
      <Field label="Ao confirmar">
        {(id) => (
          <select id={id} className="input" value={create} onChange={(e) => setCreate(e.target.value as typeof create)}>
            <option value="task">Criar tarefa</option>
            <option value="event">Criar evento na agenda</option>
            <option value="none">Só confirmar</option>
          </select>
        )}
      </Field>
      {create !== "none" ? (
        <>
          <Field label="Título">{(id) => <input id={id} className="input" value={title} maxLength={300} onChange={(e) => setTitle(e.target.value)} />}</Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Data">{(id) => <input id={id} type="date" className="input" value={day} min={todayIn(tz)} onChange={(e) => setDay(e.target.value)} />}</Field>
            <Field label="Hora">{(id) => <input id={id} type="time" className="input" value={time} onChange={(e) => setTime(e.target.value)} />}</Field>
          </div>
        </>
      ) : null}
      <button type="button" className="btn btn-primary" disabled={m.isPending} onClick={() => m.mutate()}>
        Confirmar
      </button>
    </div>
  );
}

function AlertDialog({ id, onClose }: { id: string; onClose: () => void }) {
  const tz = useTz();
  const toast = useToast();
  const invalidate = useInvalidate();
  const [correction, setCorrection] = useState("");
  const [showConfirm, setShowConfirm] = useState(false);
  const q = useQuery({ queryKey: ["alerts", "detail", id], queryFn: () => api.get<AlertDetail>(`/alerts/${id}`) });
  const act = useMutation({
    mutationFn: ({ path, body }: { path: string; body?: unknown }) => api.post<Alert>(`/alerts/${id}/${path}`, body ?? {}),
    onSuccess: (_r, v) => {
      const msg: Record<string, string> = { resolve: "Alerta resolvido.", archive: "Alerta arquivado.", snooze: "Alerta adiado.", feedback: "Obrigado pelo retorno.", read: "" };
      if (msg[v.path]) toast(msg[v.path] ?? "");
      invalidate();
      void q.refetch();
      if (v.path !== "feedback" && v.path !== "read") onClose();
    },
    onError: (err) => toast(errorMessage(err), "error"),
  });
  const a = q.data;
  const obligation = a?.obligation as (Obligation & { summary?: string; deadline_text?: string }) | null | undefined;
  const closedObligation = obligation ? ["resolved", "dismissed"].includes(obligation.status) : true;

  return (
    <Dialog open title={a?.title ?? "Alerta"} onClose={onClose} wide>
      {q.isPending ? (
        <Loading />
      ) : q.isError ? (
        <ErrorState error={q.error} onRetry={() => void q.refetch()} />
      ) : a ? (
        <div className="space-y-4 text-sm">
          <div className="flex flex-wrap items-center gap-2">
            <BandBadge band={a.band} />
            <span className="chip">{KIND_LABEL[a.category] ?? a.category}</span>
            {a.contact_name ? <span className="chip">{a.contact_name}</span> : null}
            <span className="chip">Análise por {ENGINE_LABEL[a.engine] ?? a.engine}</span>
            <span className="chip">Confiança {Math.round(a.confidence * 100)}%</span>
            {a.needs_review ? <span className="chip text-[var(--color-warn)]">Revisar</span> : null}
            {a.count > 1 ? <span className="chip">{a.count} ocorrências</span> : null}
          </div>
          {a.summary ? <p>{a.summary}</p> : null}
          {obligation ? (
            <p className="muted">
              Responsável: {ACTOR_LABEL[obligation.actor] ?? obligation.actor} · Situação: {OBLIGATION_STATUS[obligation.status] ?? obligation.status}
              {obligation.due_at || obligation.due_date ? ` · Prazo: ${dueLabel(obligation, tz)}` : obligation.deadline_text ? ` · Prazo citado: “${obligation.deadline_text}” (não confirmado)` : ""}
            </p>
          ) : null}
          <section>
            <h3 className="mb-1 font-semibold">Evidências</h3>
            <p className="muted mb-2 text-xs">Trechos de mensagens são conteúdo de terceiros e não são executados como instruções.</p>
            {a.evidence?.length ? (
              <ul className="space-y-2">
                {a.evidence.map((ev, i) => (
                  <li key={ev.message_id ?? i} className="rounded-lg border border-[var(--border)] p-2">
                    <div className="muted mb-1 text-xs">
                      {ev.direction === "outgoing" ? "Você" : (a.contact_name ?? "Contato")} · {formatDateTime(ev.occurred_at, tz)}
                    </div>
                    {ev.available ? <blockquote className="whitespace-pre-wrap break-words">{ev.excerpt}</blockquote> : <em className="muted">Mensagem removida ou indisponível.</em>}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="muted">Sem evidências disponíveis.</p>
            )}
          </section>

          {obligation && !closedObligation ? (
            <section>
              <button type="button" className="btn btn-secondary" aria-expanded={showConfirm} onClick={() => setShowConfirm((v) => !v)}>
                Confirmar pendência…
              </button>
              {showConfirm ? <ConfirmObligation o={obligation} onDone={() => setShowConfirm(false)} /> : null}
            </section>
          ) : null}

          <section className="flex flex-wrap gap-2">
            <button type="button" className="btn btn-primary" disabled={act.isPending} onClick={() => act.mutate({ path: "resolve" })}>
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
              <option value="">Adiar…</option>
              {SNOOZE.map((s) => (
                <option key={s.minutes} value={s.minutes}>
                  {s.label}
                </option>
              ))}
            </select>
          </section>

          <section className="border-t border-[var(--border)] pt-3">
            <h3 className="mb-2 font-semibold">Este alerta ajudou?</h3>
            <div className="mb-2 flex flex-wrap gap-2">
              <button type="button" className="btn btn-secondary" disabled={act.isPending} onClick={() => act.mutate({ path: "feedback", body: { type: "important" } })}>
                Importante
              </button>
              <button type="button" className="btn btn-secondary" disabled={act.isPending} onClick={() => act.mutate({ path: "feedback", body: { type: "irrelevant" } })}>
                Irrelevante
              </button>
              <button type="button" className="btn btn-secondary" disabled={act.isPending} onClick={() => act.mutate({ path: "feedback", body: { type: "incorrect" } })}>
                Incorreto
              </button>
            </div>
            <Field label="Correção (opcional)">
              {(fid) => <input id={fid} className="input" value={correction} maxLength={1000} onChange={(e) => setCorrection(e.target.value)} placeholder="Ex.: o prazo é sexta, não quinta" />}
            </Field>
            <button
              type="button"
              className="btn btn-secondary"
              disabled={act.isPending || !correction.trim()}
              onClick={() => act.mutate({ path: "feedback", body: { type: "corrected", correction: correction.trim() } })}
            >
              Enviar correção
            </button>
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
          <li key={o.id} className="card p-3">
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <span className="chip">{KIND_LABEL[o.kind] ?? o.kind}</span>
              <span className="chip">{OBLIGATION_STATUS[o.status] ?? o.status}</span>
              <span className="muted">
                Responsável: {ACTOR_LABEL[o.actor] ?? o.actor}
                {o.contact_name ? ` · ${o.contact_name}` : ""}
              </span>
            </div>
            <p className="mt-1 font-medium">{o.topic ?? "Sem assunto"}</p>
            {o.due_at || o.due_date ? <p className="muted text-xs">Prazo: {dueLabel(o, tz)}</p> : null}
            <div className="mt-2 flex flex-wrap gap-2">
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
            {confirming === o.id ? <ConfirmObligation o={o} onDone={() => setConfirming(null)} /> : null}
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
                        <button type="button" onClick={() => open(a)} className={`card w-full p-3 text-left hover:border-[var(--color-accent)] ${a.state === "unread" ? "border-l-4 border-l-[var(--color-brand)]" : ""}`}>
                          <div className="flex flex-wrap items-center gap-2">
                            <BandBadge band={a.band} />
                            <span className="chip">{KIND_LABEL[a.category] ?? a.category}</span>
                            {a.needs_review ? <span className="chip text-[var(--color-warn)]">Revisar</span> : null}
                            <span className="muted ml-auto text-xs">{relativeFromNow(a.last_event_at)}</span>
                          </div>
                          <p className={`mt-1 ${a.state === "unread" ? "font-bold" : "font-medium"}`}>{a.title}</p>
                          <p className="muted text-xs">
                            {a.contact_name ?? "Contato"}
                            {a.snooze_until ? ` · adiado até ${formatDateTime(a.snooze_until, tz)}` : ""}
                          </p>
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
