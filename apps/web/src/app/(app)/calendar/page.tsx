"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { BellRing, ChevronLeft, ChevronRight, MapPin, Plus, Repeat } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { type FormEvent, Suspense, useEffect, useMemo, useState } from "react";

import { RecurrenceField, describeRule } from "@/components/recurrence";
import { useToast } from "@/components/toast";
import { ConfirmDialog, Dialog, Empty, ErrorState, Field, Loading, PageHeader, Tabs } from "@/components/ui";
import { ApiError, api, errorMessage } from "@/lib/api";
import { useTz } from "@/lib/auth";
import { addDays, daysInMonth, formatDateTime, formatDay, formatLongDay, formatTime, startOfMonth, startOfWeek, todayIn, utcToZoned, zonedToUtcIso } from "@/lib/time";
import type { EventItem, Occurrence, ObligationPage, Reminder, ReminderPage } from "@/lib/types";

type Mode = "day" | "week" | "month";

function occurrenceDay(o: Occurrence, tz: string): string {
  if (o.all_day) return o.start_date ?? "";
  return o.start_at ? utcToZoned(o.start_at, tz).day : "";
}

/** All local days touched by an occurrence (multi-day events appear on each day). */
function occurrenceDays(o: Occurrence, tz: string): string[] {
  const first = occurrenceDay(o, tz);
  let last = first;
  if (o.all_day && o.end_date) last = addDays(o.end_date, -1) < first ? first : addDays(o.end_date, -1);
  if (!o.all_day && o.end_at) {
    const endLocal = utcToZoned(new Date(new Date(o.end_at).getTime() - 1).toISOString(), tz).day;
    last = endLocal < first ? first : endLocal;
  }
  const out: string[] = [];
  for (let d = first; d <= last && out.length < 62; d = addDays(d, 1)) out.push(d);
  return out;
}

function useInvalidateCalendar() {
  const qc = useQueryClient();
  return () => {
    void qc.invalidateQueries({ queryKey: ["events"] });
    void qc.invalidateQueries({ queryKey: ["reminders"] });
    void qc.invalidateQueries({ queryKey: ["dashboard"] });
  };
}

function EventEditor({ event, defaultDay, onClose }: { event: EventItem | null; defaultDay: string; onClose: () => void }) {
  const tz = useTz();
  const toast = useToast();
  const invalidate = useInvalidateCalendar();
  const zone = event?.timezone || tz;
  const startLocal = event?.start_at ? utcToZoned(event.start_at, zone) : null;
  const endLocal = event?.end_at ? utcToZoned(event.end_at, zone) : null;
  const [title, setTitle] = useState(event?.title ?? "");
  const [allDay, setAllDay] = useState(event?.all_day ?? false);
  const [startDay, setStartDay] = useState(event?.start_date ?? startLocal?.day ?? defaultDay);
  const [startTime, setStartTime] = useState(startLocal?.time ?? "09:00");
  const [endDay, setEndDay] = useState(event?.end_date ? addDays(event.end_date, -1) : (endLocal?.day ?? defaultDay));
  const [endTime, setEndTime] = useState(endLocal?.time ?? "10:00");
  const [location, setLocation] = useState(event?.location ?? "");
  const [description, setDescription] = useState(event?.description ?? "");
  const [rule, setRule] = useState(event?.recurrence_rule ?? "");
  const [status, setStatus] = useState(event?.status ?? "confirmed");
  const [error, setError] = useState<string | null>(null);
  const [confirmDelete, setConfirmDelete] = useState(false);

  const save = useMutation({
    mutationFn: () => {
      if (!title.trim()) throw new Error("O título é obrigatório.");
      const when = allDay
        ? { all_day: true, start_date: startDay, end_date: addDays(endDay < startDay ? startDay : endDay, 1), start_at: null, end_at: null }
        : { all_day: false, start_at: zonedToUtcIso(startDay, startTime, zone), end_at: zonedToUtcIso(endDay, endTime, zone), start_date: null, end_date: null };
      const body = { title: title.trim(), description: description.trim() || null, location: location.trim() || null, recurrence_rule: rule || null, timezone: zone, status, ...when };
      return event ? api.patch(`/events/${event.id}`, { version: event.version, ...body }) : api.post("/events", body);
    },
    onSuccess: () => {
      toast(event ? "Evento atualizado." : "Evento criado.");
      invalidate();
      onClose();
    },
    onError: (err) => setError(err instanceof ApiError && err.status === 409 ? "O evento foi alterado em outro lugar. Reabra para ver a versão atual." : errorMessage(err)),
  });
  const remove = useMutation({
    mutationFn: () => api.del(`/events/${event?.id}`),
    onSuccess: () => {
      toast("Evento excluído");
      invalidate();
      onClose();
    },
    onError: (err) => toast(errorMessage(err), "error"),
  });

  const submit = (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    save.mutate();
  };

  return (
    <Dialog open title={event ? "Editar evento" : "Novo evento"} onClose={onClose} wide>
      <form onSubmit={submit} noValidate>
        <Field label="Título">{(id) => <input id={id} className="input" value={title} maxLength={300} onChange={(e) => setTitle(e.target.value)} />}</Field>
        <label className="mb-3 flex min-h-11 items-center gap-3 text-sm font-medium">
          <input type="checkbox" className="h-5 w-5" checked={allDay} onChange={(e) => setAllDay(e.target.checked)} /> Dia inteiro
        </label>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Início">{(id) => <input id={id} type="date" className="input" value={startDay} onChange={(e) => setStartDay(e.target.value)} />}</Field>
          {!allDay ? <Field label="Hora início">{(id) => <input id={id} type="time" className="input" value={startTime} onChange={(e) => setStartTime(e.target.value)} />}</Field> : <div />}
          <Field label="Fim">{(id) => <input id={id} type="date" className="input" value={endDay} min={startDay} onChange={(e) => setEndDay(e.target.value)} />}</Field>
          {!allDay ? <Field label="Hora fim">{(id) => <input id={id} type="time" className="input" value={endTime} onChange={(e) => setEndTime(e.target.value)} />}</Field> : <div />}
        </div>
        <p className="muted mb-3 text-xs">Fuso do evento: {zone}</p>
        <Field label="Local">{(id) => <input id={id} className="input" value={location} maxLength={300} onChange={(e) => setLocation(e.target.value)} />}</Field>
        <RecurrenceField value={rule} onChange={setRule} />
        <Field label="Situação">
          {(id) => (
            <select id={id} className="input" value={status} onChange={(e) => setStatus(e.target.value as typeof status)}>
              <option value="confirmed">Confirmado</option>
              <option value="tentative">A confirmar</option>
              <option value="cancelled">Cancelado</option>
            </select>
          )}
        </Field>
        <Field label="Descrição">{(id) => <textarea id={id} className="input min-h-20" value={description} onChange={(e) => setDescription(e.target.value)} />}</Field>
        {error ? (
          <p role="alert" className="mb-3 text-sm font-medium text-[var(--color-urgent)]">
            {error}
          </p>
        ) : null}
        <div className="flex flex-wrap justify-between gap-2">
          {event ? (
            <button type="button" className="btn btn-ghost text-[var(--color-urgent)]" onClick={() => setConfirmDelete(true)}>
              Excluir {event.recurrence_rule ? "série" : "evento"}
            </button>
          ) : (
            <span />
          )}
          <div className="flex gap-2">
            <button type="button" className="btn btn-secondary" onClick={onClose}>
              Cancelar
            </button>
            <button type="submit" className="btn btn-primary" disabled={save.isPending}>
              Salvar
            </button>
          </div>
        </div>
      </form>
      <ConfirmDialog
        open={confirmDelete}
        title="Excluir evento?"
        message={event?.recurrence_rule ? "Todas as ocorrências desta série serão excluídas." : "O evento será excluído."}
        confirmLabel="Excluir"
        danger
        busy={remove.isPending}
        onConfirm={() => remove.mutate()}
        onClose={() => setConfirmDelete(false)}
      />
    </Dialog>
  );
}

function OccurrenceDialog({ occ, onClose, onEdit }: { occ: Occurrence; onClose: () => void; onEdit: (e: EventItem) => void }) {
  const tz = useTz();
  const toast = useToast();
  const invalidate = useInvalidateCalendar();
  const event = useQuery({ queryKey: ["events", "detail", occ.event_id], queryFn: () => api.get<EventItem>(`/events/${occ.event_id}`) });
  const exclude = useMutation({
    mutationFn: () => api.post(`/events/${occ.event_id}/exclude`, { version: event.data?.version, occurrence: occ.all_day ? occ.start_date : occ.start_at }),
    onSuccess: () => {
      toast("Ocorrência cancelada");
      invalidate();
      onClose();
    },
    onError: (err) => toast(errorMessage(err), "error"),
  });
  return (
    <Dialog open title={occ.title} onClose={onClose}>
      <div className="space-y-2 text-sm">
        <p>{occ.all_day ? `Dia inteiro · ${formatDay(occ.start_date, { weekday: "long", day: "numeric", month: "long" })}` : `${formatDateTime(occ.start_at, tz)} – ${formatTime(occ.end_at, tz)}`}</p>
        {occ.location ? (
          <p className="flex items-center gap-1">
            <MapPin aria-hidden className="h-4 w-4" /> {occ.location}
          </p>
        ) : null}
        {occ.recurring ? (
          <p className="muted flex items-center gap-1">
            <Repeat aria-hidden className="h-4 w-4" /> {describeRule(event.data?.recurrence_rule)}
          </p>
        ) : null}
        {occ.status === "tentative" ? <p className="chip text-[var(--color-warn)]">A confirmar</p> : null}
        {occ.conflicts_with?.length ? <p className="font-medium text-[var(--color-warn)]">Conflita com outro compromisso neste horário.</p> : null}
        {event.data?.description ? <p className="whitespace-pre-wrap">{event.data.description}</p> : null}
        {event.isError ? <ErrorState error={event.error} onRetry={() => void event.refetch()} /> : null}
      </div>
      <div className="mt-5 flex flex-wrap justify-end gap-2">
        {occ.recurring ? (
          <button type="button" className="btn btn-secondary" disabled={!event.data || exclude.isPending} onClick={() => exclude.mutate()}>
            Cancelar só esta ocorrência
          </button>
        ) : null}
        <button type="button" className="btn btn-primary" disabled={!event.data} onClick={() => event.data && onEdit(event.data)}>
          Editar {occ.recurring ? "série" : ""}
        </button>
      </div>
    </Dialog>
  );
}

function ReminderEditor({ reminder, onClose }: { reminder: Reminder | null; onClose: () => void }) {
  const tz = useTz();
  const toast = useToast();
  const invalidate = useInvalidateCalendar();
  const zone = reminder?.timezone || tz;
  const local = reminder ? utcToZoned(reminder.schedule_at, zone) : null;
  const [subject, setSubject] = useState(reminder?.subject ?? "");
  const [day, setDay] = useState(local?.day ?? todayIn(tz));
  const [time, setTime] = useState(local?.time ?? "09:00");
  const [rule, setRule] = useState(reminder?.recurrence_rule ?? "");
  const [push, setPush] = useState(reminder ? reminder.channels.includes("web_push") : true);
  const [grok, setGrok] = useState(reminder ? reminder.channels.includes("grok") : false);
  const [critical, setCritical] = useState(reminder?.critical ?? false);
  const [error, setError] = useState<string | null>(null);
  const save = useMutation({
    mutationFn: () => {
      if (!subject.trim()) throw new Error("Informe o assunto.");
      const channels = ["in_app", ...(push ? ["web_push"] : []), ...(grok ? ["grok"] : [])];
      const body = { subject: subject.trim(), schedule_at: zonedToUtcIso(day, time, zone), timezone: zone, recurrence_rule: rule || null, channels, critical };
      return reminder ? api.patch(`/reminders/${reminder.id}`, { version: reminder.version, ...body }) : api.post("/reminders", body);
    },
    onSuccess: () => {
      toast(reminder ? "Lembrete atualizado." : "Lembrete agendado.");
      invalidate();
      onClose();
    },
    onError: (err) => setError(errorMessage(err)),
  });
  return (
    <Dialog open title={reminder ? "Editar lembrete" : "Novo lembrete"} onClose={onClose}>
      <form
        noValidate
        onSubmit={(e) => {
          e.preventDefault();
          setError(null);
          save.mutate();
        }}
      >
        <Field label="Assunto">{(id) => <input id={id} className="input" value={subject} maxLength={300} onChange={(e) => setSubject(e.target.value)} />}</Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Data">{(id) => <input id={id} type="date" className="input" value={day} onChange={(e) => setDay(e.target.value)} />}</Field>
          <Field label="Hora">{(id) => <input id={id} type="time" className="input" value={time} onChange={(e) => setTime(e.target.value)} />}</Field>
        </div>
        <RecurrenceField value={rule} onChange={setRule} />
        <fieldset className="mb-3 space-y-1 text-sm">
          <legend className="label">Canais (o Inbox sempre recebe)</legend>
          <label className="flex min-h-11 items-center gap-3">
            <input type="checkbox" className="h-5 w-5" checked={push} onChange={(e) => setPush(e.target.checked)} /> Notificação push
          </label>
          <label className="flex min-h-11 items-center gap-3">
            <input type="checkbox" className="h-5 w-5" checked={grok} onChange={(e) => setGrok(e.target.checked)} /> Rotina do Grok (se configurada)
          </label>
          <label className="flex min-h-11 items-center gap-3">
            <input type="checkbox" className="h-5 w-5" checked={critical} onChange={(e) => setCritical(e.target.checked)} /> Crítico (pode tocar no horário silencioso, se permitido nos ajustes)
          </label>
        </fieldset>
        {error ? (
          <p role="alert" className="mb-3 text-sm font-medium text-[var(--color-urgent)]">
            {error}
          </p>
        ) : null}
        <div className="flex justify-end gap-2">
          <button type="button" className="btn btn-secondary" onClick={onClose}>
            Cancelar
          </button>
          <button type="submit" className="btn btn-primary" disabled={save.isPending}>
            Salvar
          </button>
        </div>
      </form>
    </Dialog>
  );
}

function Reminders() {
  const tz = useTz();
  const toast = useToast();
  const invalidate = useInvalidateCalendar();
  const [status, setStatus] = useState("active");
  const [editing, setEditing] = useState<Reminder | null | "new">(null);
  const [deleting, setDeleting] = useState<Reminder | null>(null);
  const q = useQuery({ queryKey: ["reminders", status], queryFn: () => api.get<ReminderPage>("/reminders", { status, limit: 100 }) });
  const act = useMutation({
    mutationFn: ({ r, path, body }: { r: Reminder; path: string; body?: unknown }) => api.post(`/reminders/${r.id}/${path}`, body ?? {}),
    onSuccess: () => invalidate(),
    onError: (err) => toast(errorMessage(err), "error"),
  });
  const remove = useMutation({
    mutationFn: (r: Reminder) => api.del(`/reminders/${r.id}`),
    onSuccess: () => {
      setDeleting(null);
      toast("Lembrete excluído");
      invalidate();
    },
    onError: (err) => toast(errorMessage(err), "error"),
  });
  return (
    <section className="mt-6" aria-label="Lembretes">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <h2 className="flex items-center gap-2 text-lg font-semibold">
          <BellRing aria-hidden className="h-5 w-5" /> Lembretes
        </h2>
        <div className="flex gap-2">
          <label htmlFor="rem-status" className="sr-only">
            Situação dos lembretes
          </label>
          <select id="rem-status" className="input w-auto" value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="active">Ativos</option>
            <option value="paused">Pausados</option>
            <option value="done">Concluídos</option>
          </select>
          <button type="button" className="btn btn-primary" onClick={() => setEditing("new")}>
            <Plus aria-hidden className="h-4 w-4" /> Lembrete
          </button>
        </div>
      </div>
      {q.isPending ? (
        <Loading />
      ) : q.isError ? (
        <ErrorState error={q.error} onRetry={() => void q.refetch()} />
      ) : q.data.items.length ? (
        <ul className="space-y-2">
          {q.data.items.map((r) => (
            <li key={r.id} className="card p-3">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="min-w-0">
                  <p className="font-medium">{r.subject}</p>
                  <p className="muted text-xs">
                    {r.snoozed_until ? `Adiado para ${formatDateTime(r.snoozed_until, tz)}` : r.next_run_at ? `Próximo: ${formatDateTime(r.next_run_at, tz)}` : `Agendado: ${formatDateTime(r.schedule_at, tz)}`}
                    {r.recurrence_rule ? ` · ${describeRule(r.recurrence_rule)}` : ""}
                    {r.critical ? " · crítico" : ""}
                  </p>
                </div>
                <div className="flex flex-wrap gap-1">
                  {r.status === "active" ? (
                    <>
                      <button type="button" className="btn btn-ghost" onClick={() => act.mutate({ r, path: "snooze", body: { minutes: 60 } })}>
                        Adiar 1h
                      </button>
                      <button type="button" className="btn btn-ghost" onClick={() => act.mutate({ r, path: "pause", body: { version: r.version } })}>
                        Pausar
                      </button>
                    </>
                  ) : null}
                  {r.status === "paused" ? (
                    <button type="button" className="btn btn-ghost" onClick={() => act.mutate({ r, path: "resume", body: { version: r.version } })}>
                      Retomar
                    </button>
                  ) : null}
                  <button type="button" className="btn btn-ghost" onClick={() => setEditing(r)}>
                    Editar
                  </button>
                  <button type="button" className="btn btn-ghost text-[var(--color-urgent)]" onClick={() => setDeleting(r)}>
                    Excluir
                  </button>
                </div>
              </div>
            </li>
          ))}
        </ul>
      ) : (
        <Empty title="Nenhum lembrete neste filtro" />
      )}
      {editing ? <ReminderEditor reminder={editing === "new" ? null : editing} onClose={() => setEditing(null)} /> : null}
      <ConfirmDialog
        open={Boolean(deleting)}
        title="Excluir lembrete?"
        message={`“${deleting?.subject ?? ""}” não será mais disparado.`}
        confirmLabel="Excluir"
        danger
        busy={remove.isPending}
        onConfirm={() => deleting && remove.mutate(deleting)}
        onClose={() => setDeleting(null)}
      />
    </section>
  );
}

function CalendarInner() {
  const tz = useTz();
  const toast = useToast();
  const router = useRouter();
  const params = useSearchParams();
  const eventId = params.get("event");
  const today = todayIn(tz);
  const [mode, setMode] = useState<Mode>("week");
  const [anchor, setAnchor] = useState(today);
  const [openOcc, setOpenOcc] = useState<Occurrence | null>(null);
  const [editing, setEditing] = useState<EventItem | null | "new">(null);

  useEffect(() => {
    if (!eventId) return;
    api
      .get<EventItem>(`/events/${eventId}`)
      .then((ev) => {
        const day = ev.all_day ? ev.start_date : ev.start_at ? utcToZoned(ev.start_at, ev.timezone || tz).day : null;
        if (day) {
          setAnchor(day);
          setMode("day");
        }
        setEditing(ev);
      })
      .catch((err: unknown) => toast(errorMessage(err), "error"));
    router.replace("/calendar", { scroll: false });
  }, [eventId, router, toast, tz]);

  const range = useMemo(() => {
    if (mode === "day") return { first: anchor, days: 1 };
    if (mode === "week") return { first: startOfWeek(anchor), days: 7 };
    const first = startOfMonth(anchor);
    return { first, days: daysInMonth(anchor) };
  }, [mode, anchor]);
  const from = zonedToUtcIso(range.first, "00:00", tz);
  const to = zonedToUtcIso(addDays(range.first, range.days), "00:00", tz);

  const q = useQuery({ queryKey: ["events", from, to], queryFn: () => api.get<Occurrence[]>("/events", { from, to }) });
  const suggestions = useQuery({
    queryKey: ["obligations", "meetings"],
    queryFn: () => api.get<ObligationPage>("/obligations", { kind: "meeting", status: "proposed", limit: 10 }),
  });

  const byDay = useMemo(() => {
    const map = new Map<string, Occurrence[]>();
    for (const o of q.data ?? []) {
      for (const d of occurrenceDays(o, tz)) map.set(d, [...(map.get(d) ?? []), o]);
    }
    return map;
  }, [q.data, tz]);

  const step = (dir: number) => {
    if (mode === "day") setAnchor(addDays(anchor, dir));
    else if (mode === "week") setAnchor(addDays(anchor, dir * 7));
    else {
      const [y, m] = anchor.split("-").map(Number);
      const next = new Date(Date.UTC(y ?? 1970, (m ?? 1) - 1 + dir, 1));
      setAnchor(next.toISOString().slice(0, 10));
    }
  };

  const title =
    mode === "day"
      ? formatLongDay(anchor)
      : mode === "week"
        ? `${formatDay(range.first)} – ${formatDay(addDays(range.first, 6))}`
        : formatDay(anchor, { month: "long", year: "numeric" });

  const days = Array.from({ length: range.days }, (_, i) => addDays(range.first, i));
  const chip = (o: Occurrence) => (
    <button
      key={`${o.occurrence_key}`}
      type="button"
      onClick={() => setOpenOcc(o)}
      className={`block w-full truncate rounded-md px-2 py-1 text-left text-xs font-medium ${o.status === "tentative" ? "border border-dashed border-[var(--color-accent)]" : "bg-[var(--color-accent-soft)] text-[var(--color-brand)]"} ${o.conflicts_with?.length ? "ring-2 ring-[var(--color-warn)]" : ""}`}
    >
      {o.all_day ? "" : `${formatTime(o.start_at, tz)} `}
      {o.title}
    </button>
  );

  return (
    <>
      <PageHeader
        title="Agenda"
        actions={
          <button type="button" className="btn btn-primary" onClick={() => setEditing("new")}>
            <Plus aria-hidden className="h-4 w-4" /> Evento
          </button>
        }
      />
      <Tabs
        label="Visualização"
        value={mode}
        onChange={setMode}
        options={[
          { value: "day", label: "Dia" },
          { value: "week", label: "Semana" },
          { value: "month", label: "Mês" },
        ]}
      />
      <div className="mb-3 flex items-center gap-2">
        <button type="button" className="btn btn-secondary" aria-label="Anterior" onClick={() => step(-1)}>
          <ChevronLeft aria-hidden className="h-5 w-5" />
        </button>
        <button type="button" className="btn btn-secondary" onClick={() => setAnchor(today)}>
          Hoje
        </button>
        <button type="button" className="btn btn-secondary" aria-label="Próximo" onClick={() => step(1)}>
          <ChevronRight aria-hidden className="h-5 w-5" />
        </button>
        <h2 className="ml-2 text-base font-semibold first-letter:uppercase">{title}</h2>
      </div>

      {suggestions.data?.items.length ? (
        <div className="card mb-3 p-3 text-sm">
          <p className="font-semibold">Sugestões de reunião detectadas</p>
          <ul className="mt-1 list-disc pl-5">
            {suggestions.data.items.map((s) => (
              <li key={s.id}>
                {s.topic ?? "Reunião"}
                {s.contact_name ? ` · ${s.contact_name}` : ""}
              </li>
            ))}
          </ul>
          <Link href="/inbox" className="mt-2 inline-block font-medium text-[var(--color-brand)] underline dark:text-[var(--color-accent)]">
            Revisar e confirmar no Inbox → Pendências
          </Link>
        </div>
      ) : null}

      {q.isPending ? (
        <Loading />
      ) : q.isError ? (
        <ErrorState error={q.error} onRetry={() => void q.refetch()} />
      ) : mode === "month" ? (
        <div className="grid grid-cols-7 gap-1 text-xs" role="grid" aria-label="Mês">
          {["seg", "ter", "qua", "qui", "sex", "sáb", "dom"].map((d) => (
            <div key={d} role="columnheader" className="muted p-1 text-center font-semibold uppercase">
              {d}
            </div>
          ))}
          {Array.from({ length: (new Date(`${range.first}T00:00:00Z`).getUTCDay() + 6) % 7 }, (_, i) => (
            <div key={`pad-${i}`} />
          ))}
          {days.map((d) => (
            <div key={d} role="gridcell" className={`card min-h-20 p-1 ${d === today ? "border-[var(--color-brand)]" : ""}`}>
              <button type="button" className="mb-1 font-semibold hover:underline" onClick={() => { setAnchor(d); setMode("day"); }} aria-label={`Ver ${formatLongDay(d)}`}>
                {Number(d.slice(8))}
              </button>
              <div className="space-y-0.5">{(byDay.get(d) ?? []).slice(0, 3).map(chip)}</div>
              {(byDay.get(d)?.length ?? 0) > 3 ? <p className="muted">+{(byDay.get(d)?.length ?? 0) - 3}</p> : null}
            </div>
          ))}
        </div>
      ) : (
        <>
        {!q.data.length && mode === "week" ? <p className="muted mb-3 text-sm">Nenhum compromisso nesta semana</p> : null}
        <div className="card divide-y divide-[var(--border)] px-4">
          {days.map((d) => (
            <section key={d} className="flex flex-wrap items-center gap-x-4 gap-y-1 py-3" aria-label={formatLongDay(d)}>
              <h3 className={`flex min-w-0 flex-1 items-center gap-2 text-sm sm:w-64 sm:flex-none sm:whitespace-nowrap ${d === today ? "font-semibold" : "font-medium"}`}>
                {d === today ? <span aria-label="Hoje" className="dot text-[var(--color-accent)]" /> : null}
                <span className="first-letter:uppercase">{formatLongDay(d)}</span>
              </h3>
              {byDay.get(d)?.length ? <div className="min-w-0 basis-full space-y-1 sm:basis-0 sm:flex-1">{byDay.get(d)?.map(chip)}</div> : <p className="muted text-sm">Livre</p>}
            </section>
          ))}
        </div>
        </>
      )}

      <Reminders />

      {openOcc ? (
        <OccurrenceDialog
          occ={openOcc}
          onClose={() => setOpenOcc(null)}
          onEdit={(e) => {
            setOpenOcc(null);
            setEditing(e);
          }}
        />
      ) : null}
      {editing ? <EventEditor event={editing === "new" ? null : editing} defaultDay={mode === "day" ? anchor : today} onClose={() => setEditing(null)} /> : null}
    </>
  );
}

export default function CalendarPage() {
  return (
    <Suspense fallback={<Loading />}>
      <CalendarInner />
    </Suspense>
  );
}
