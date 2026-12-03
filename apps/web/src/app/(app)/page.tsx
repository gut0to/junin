"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronRight } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";

import { useToast } from "@/components/toast";
import { BandBadge, ErrorState, Loading, PageHeader } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import { useTz } from "@/lib/auth";
import { dueLabel, formatDay, formatLongDay, formatTime, utcToZoned } from "@/lib/time";
import type { BriefObligation, BriefTask, Dashboard, Occurrence } from "@/lib/types";

/** One figure of the day. The whole tile is a link to where those items live. */
function Figure({ href, label, value, tone }: { href: string; label: string; value: number; tone?: "urgent" | "accent" }) {
  const color = value === 0 ? "muted" : tone === "urgent" ? "text-[var(--color-urgent)]" : tone === "accent" ? "text-[var(--color-accent)]" : "";
  return (
    <Link href={href} className="card group flex min-w-0 flex-col gap-2 p-4 transition-colors hover:border-[color-mix(in_srgb,var(--fg)_22%,transparent)]">
      <span className="muted flex items-center justify-between text-sm">
        {label}
        <ChevronRight aria-hidden className="h-4 w-4 opacity-0 transition-opacity group-hover:opacity-100" strokeWidth={1.5} />
      </span>
      <span className={`text-[2rem] font-medium leading-none tabular-nums ${color}`}>{value}</span>
    </Link>
  );
}

function Section({ title, href, linkLabel, children }: { title: string; href: string; linkLabel: string; children: ReactNode }) {
  return (
    <section className="card p-2" aria-label={title}>
      <div className="flex items-center justify-between px-3 pb-1 pt-2">
        <h2 className="text-[0.9375rem] font-medium">{title}</h2>
        <Link href={href} className="muted text-xs transition-colors hover:text-[var(--fg)]">
          {linkLabel}
        </Link>
      </div>
      <ul>{children}</ul>
    </section>
  );
}

/** A full-width clickable row: title, quiet context, and the deadline as a stamp on the right. */
function Row({ href, title, context, due, dueTone, lead, control }: { href: string; title: string; context?: string | null; due?: string; dueTone?: "urgent"; lead?: ReactNode; control?: ReactNode }) {
  return (
    <li className="flex items-center rounded-lg transition-colors hover:bg-[var(--raised)]">
      {control ? <span className="flex h-11 w-11 shrink-0 items-center justify-center">{control}</span> : null}
      <Link href={href} className={`flex min-h-11 min-w-0 flex-1 items-center gap-3 py-2 pr-3 text-sm ${control ? "" : "pl-3"}`}>
        {lead}
        <span className="min-w-0 flex-1 truncate">
          {title}
          {context ? <span className="muted"> · {context}</span> : null}
        </span>
        {due ? <span className={`due shrink-0 ${dueTone === "urgent" ? "text-[var(--color-urgent)]" : "muted"}`}>{due}</span> : null}
      </Link>
    </li>
  );
}

function TaskRow({ t, overdue }: { t: BriefTask; overdue?: boolean }) {
  const tz = useTz();
  const qc = useQueryClient();
  const toast = useToast();
  const done = useMutation({
    mutationFn: () => api.post(`/tasks/${t.id}/complete`, { version: t.version }),
    onSuccess: () => {
      toast("Tarefa concluída");
      void qc.invalidateQueries();
    },
    onError: (err) => toast(errorMessage(err), "error"),
  });
  return (
    <Row
      href={`/tasks?open=${t.id}`}
      title={t.title}
      due={dueLabel(t, tz)}
      dueTone={overdue ? "urgent" : undefined}
      control={<input type="checkbox" className="h-[18px] w-[18px] accent-[var(--color-brand)]" aria-label={`Concluir ${t.title}`} disabled={done.isPending} onChange={() => done.mutate()} />}
    />
  );
}

function eventWhen(e: Occurrence, tz: string): string {
  if (e.all_day) return e.start_date ? `${formatDay(e.start_date)} · dia todo` : "Dia todo";
  return `${e.start_at ? formatDay(utcToZoned(e.start_at, tz).day) : ""} ${formatTime(e.start_at, tz)}`.trim();
}

function obligationHref(o: BriefObligation): string {
  return o.alert_id ? `/inbox?open=${o.alert_id}` : "/inbox?view=obligations";
}

export default function TodayPage() {
  const tz = useTz();
  const q = useQuery({
    queryKey: ["dashboard"],
    queryFn: () => api.get<Dashboard>("/dashboard"),
    refetchInterval: 60_000,
  });

  if (q.isPending) return <Loading />;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => void q.refetch()} />;
  const d = q.data;
  const tasks = d.overdue_tasks.length + d.today_tasks.length;
  const empty = [d.urgent_alerts.length ? null : "nenhum alerta importante", d.today_events.length ? null : "nenhum compromisso hoje", tasks ? null : "nenhuma tarefa para hoje"].filter(Boolean);

  return (
    <>
      <PageHeader title="Hoje" subtitle={<span className="first-letter:uppercase">{formatLongDay(d.date)}</span>} />
      <p className="sr-only" aria-live="polite">
        {d.headline}
      </p>

      <div className="mb-6 grid grid-cols-2 gap-3 md:grid-cols-4">
        <Figure href="/tasks" label="Atrasadas" value={d.overdue_tasks.length} tone="urgent" />
        <Figure href="/tasks" label="Para hoje" value={d.today_tasks.length} tone="accent" />
        <Figure href="/inbox" label="Alertas não lidos" value={d.unread_alerts} />
        <Figure href="/inbox?view=obligations" label="Aguardando retorno" value={d.waiting_on_others.length} />
      </div>

      <div className="grid grid-cols-1 gap-4 md:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <div className="min-w-0 space-y-4">
          {tasks ? (
            <Section title="Tarefas" href="/tasks" linkLabel="Todas as tarefas">
              {d.overdue_tasks.map((t) => (
                <TaskRow key={t.id} t={t} overdue />
              ))}
              {d.today_tasks.map((t) => (
                <TaskRow key={t.id} t={t} />
              ))}
            </Section>
          ) : null}
          {d.urgent_alerts.length ? (
            <Section title="Alertas importantes" href="/inbox" linkLabel="Abrir inbox">
              {d.urgent_alerts.map((a) => (
                <Row key={a.id} href={`/inbox?open=${a.id}`} title={a.title} context={a.contact} lead={<BandBadge band={a.band} />} />
              ))}
            </Section>
          ) : null}
          {d.new_promises.length ? (
            <Section title="Você prometeu" href="/inbox?view=obligations" linkLabel="Pendências">
              {d.new_promises.map((o) => (
                <Row key={o.id} href={obligationHref(o)} title={o.topic ?? "Sem assunto"} context={o.contact} due={o.due_at || o.due_date ? dueLabel(o, tz) : undefined} />
              ))}
            </Section>
          ) : null}
        </div>

        <div className="min-w-0 space-y-4">
          {d.today_events.length || d.upcoming_events.length ? (
            <Section title="Agenda" href="/calendar" linkLabel="Abrir agenda">
              {[...d.today_events, ...d.upcoming_events].map((e) => (
                <Row
                  key={e.occurrence_key}
                  href={`/calendar?event=${e.event_id}`}
                  title={e.title}
                  due={eventWhen(e, tz)}
                  lead={e.conflicts_with?.length ? <span className="dot text-[var(--color-warn)]" title="Conflito de horário" /> : undefined}
                />
              ))}
            </Section>
          ) : null}
          {d.waiting_on_others.length ? (
            <Section title="Aguardando retorno" href="/inbox?view=obligations" linkLabel="Pendências">
              {d.waiting_on_others.map((o) => (
                <Row key={o.id} href={obligationHref(o)} title={o.topic ?? "Sem assunto"} context={o.contact} due={o.due_at || o.due_date ? dueLabel(o, tz) : undefined} />
              ))}
            </Section>
          ) : null}
        </div>
      </div>

      {empty.length ? <p className="muted mt-6 text-sm first-letter:uppercase">{empty.join(", ")}</p> : null}
      <p className="muted mt-2 text-xs">Atualizado às {formatTime(d.as_of, d.timezone)}, a partir dos seus dados</p>
    </>
  );
}
