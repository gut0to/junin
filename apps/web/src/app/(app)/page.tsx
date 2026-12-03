"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarClock, Clock3, Hourglass } from "lucide-react";
import Link from "next/link";

import { useToast } from "@/components/toast";
import { BandBadge, ErrorState, Loading, PageHeader } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import { useMe, useTz } from "@/lib/auth";
import { dueLabel, formatDay, formatLongDay, formatTime, utcToZoned } from "@/lib/time";
import type { BriefObligation, BriefTask, Dashboard, Occurrence } from "@/lib/types";

function Section({ title, count, children, empty }: { title: string; count?: number; children: React.ReactNode; empty: string }) {
  return (
    <section className="card p-4" aria-label={title}>
      <h2 className="mb-2 flex items-center gap-2 text-base font-bold">
        {title}
        {count ? <span className="chip">{count}</span> : null}
      </h2>
      {count ? children : <p className="muted text-sm">{empty}</p>}
    </section>
  );
}

function TaskRow({ t, overdue }: { t: BriefTask; overdue?: boolean }) {
  const tz = useTz();
  const qc = useQueryClient();
  const toast = useToast();
  const done = useMutation({
    mutationFn: () => api.post(`/tasks/${t.id}/complete`, { version: t.version }),
    onSuccess: () => {
      toast("Tarefa concluída.");
      void qc.invalidateQueries();
    },
    onError: (err) => toast(errorMessage(err), "error"),
  });
  return (
    <li className="flex min-h-11 items-center gap-3 py-1">
      <input type="checkbox" className="h-5 w-5 shrink-0" aria-label={`Concluir ${t.title}`} disabled={done.isPending} onChange={() => done.mutate()} />
      <Link href={`/tasks?open=${t.id}`} className="min-w-0 flex-1 truncate hover:underline">
        {t.title}
      </Link>
      <span className={`text-xs ${overdue ? "font-semibold text-[var(--color-urgent)]" : "muted"}`}>{dueLabel(t, tz)}</span>
    </li>
  );
}

function EventRow({ e }: { e: Occurrence }) {
  const tz = useTz();
  return (
    <li className="flex min-h-11 items-center gap-3 py-1">
      <span className="muted w-24 shrink-0 text-xs">
        {e.all_day ? `Dia inteiro${e.start_date ? ` · ${formatDay(e.start_date)}` : ""}` : `${e.start_at ? formatDay(utcToZoned(e.start_at, tz).day) : ""} ${formatTime(e.start_at, tz)}`}
      </span>
      <Link href="/calendar" className="min-w-0 flex-1 truncate hover:underline">
        {e.title}
      </Link>
      {e.conflicts_with?.length ? <span className="chip text-[var(--color-warn)]">Conflito</span> : null}
    </li>
  );
}

function ObligationRow({ o }: { o: BriefObligation }) {
  const tz = useTz();
  return (
    <li className="flex min-h-11 items-center gap-3 py-1 text-sm">
      <span className="min-w-0 flex-1 truncate">
        {o.topic ?? "Sem assunto"}
        {o.contact ? <span className="muted"> · {o.contact}</span> : null}
      </span>
      <span className="muted text-xs">{dueLabel(o, tz)}</span>
    </li>
  );
}

export default function TodayPage() {
  const me = useMe();
  const q = useQuery({ queryKey: ["dashboard"], queryFn: () => api.get<Dashboard>("/dashboard"), refetchInterval: 60_000 });

  if (q.isPending) return <Loading />;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => void q.refetch()} />;
  const d = q.data;

  return (
    <>
      <PageHeader title={`Olá, ${me.display_name.split(" ")[0]}`} subtitle={<span className="first-letter:uppercase">{formatLongDay(d.date)}</span>} />
      <p className="card mb-4 p-4 font-medium" aria-live="polite">
        {d.headline}
      </p>
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        <Section title="Alertas importantes" count={d.urgent_alerts.length} empty="Nenhum alerta crítico ou de alta prioridade.">
          <ul className="divide-y divide-[var(--border)]">
            {d.urgent_alerts.map((a) => (
              <li key={a.id} className="flex min-h-11 items-center gap-2 py-1">
                <BandBadge band={a.band} />
                <Link href={`/inbox?open=${a.id}`} className="min-w-0 flex-1 truncate hover:underline">
                  {a.title}
                </Link>
                {a.contact ? <span className="muted min-w-0 max-w-[45%] truncate text-xs">{a.contact}</span> : null}
              </li>
            ))}
          </ul>
        </Section>
        <Section title="Agenda de hoje" count={d.today_events.length} empty="Nenhum compromisso hoje.">
          <ul className="divide-y divide-[var(--border)]">
            {d.today_events.map((e) => (
              <EventRow key={e.occurrence_key} e={e} />
            ))}
          </ul>
        </Section>
        <Section title="Atrasadas" count={d.overdue_tasks.length} empty="Nada atrasado.">
          <ul className="divide-y divide-[var(--border)]">
            {d.overdue_tasks.map((t) => (
              <TaskRow key={t.id} t={t} overdue />
            ))}
          </ul>
        </Section>
        <Section title="Para hoje" count={d.today_tasks.length} empty="Nenhuma tarefa com prazo hoje.">
          <ul className="divide-y divide-[var(--border)]">
            {d.today_tasks.map((t) => (
              <TaskRow key={t.id} t={t} />
            ))}
          </ul>
        </Section>
        <Section title="Promessas recentes suas" count={d.new_promises.length} empty="Nenhuma promessa nova nas últimas 24h.">
          <div className="muted mb-1 flex items-center gap-1 text-xs">
            <Clock3 aria-hidden className="h-3.5 w-3.5" /> Detectadas nas conversas autorizadas
          </div>
          <ul className="divide-y divide-[var(--border)]">
            {d.new_promises.map((o) => (
              <ObligationRow key={o.id} o={o} />
            ))}
          </ul>
        </Section>
        <Section title="Aguardando retorno" count={d.waiting_on_others.length} empty="Ninguém te devendo resposta.">
          <div className="muted mb-1 flex items-center gap-1 text-xs">
            <Hourglass aria-hidden className="h-3.5 w-3.5" /> Coisas que outras pessoas ficaram de fazer
          </div>
          <ul className="divide-y divide-[var(--border)]">
            {d.waiting_on_others.map((o) => (
              <ObligationRow key={o.id} o={o} />
            ))}
          </ul>
        </Section>
      </div>
      {d.upcoming_events.length ? (
        <section className="card mt-4 p-4" aria-label="Próximos dias">
          <h2 className="mb-2 flex items-center gap-2 text-base font-bold">
            <CalendarClock aria-hidden className="h-4 w-4" /> Próximos dias
          </h2>
          <ul className="divide-y divide-[var(--border)]">
            {d.upcoming_events.map((e) => (
              <EventRow key={e.occurrence_key} e={e} />
            ))}
          </ul>
        </section>
      ) : null}
      <p className="muted mt-4 text-xs">Atualizado {formatTime(d.as_of, d.timezone)} · resumo gerado sem IA a partir dos seus dados.</p>
    </>
  );
}
