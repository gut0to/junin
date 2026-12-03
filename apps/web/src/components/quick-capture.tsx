"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";

import { api, errorMessage } from "@/lib/api";
import { useTz } from "@/lib/auth";
import { todayIn, zonedToUtcIso } from "@/lib/time";

import { useToast } from "./toast";
import { Dialog, Field, Tabs } from "./ui";

type Kind = "task" | "note" | "reminder";

export function QuickCapture({ open, onClose }: { open: boolean; onClose: () => void }) {
  const tz = useTz();
  const qc = useQueryClient();
  const toast = useToast();
  const [kind, setKind] = useState<Kind>("task");
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [day, setDay] = useState("");
  const [time, setTime] = useState("");
  const [error, setError] = useState<string | null>(null);

  const reset = () => {
    setTitle("");
    setBody("");
    setDay("");
    setTime("");
    setError(null);
  };

  const save = useMutation({
    mutationFn: async () => {
      const t = title.trim();
      if (!t) throw new Error("Escreva um título.");
      if (kind === "task") {
        return api.post("/tasks", {
          title: t,
          description: body.trim() || null,
          due_date: day && !time ? day : null,
          due_at: day && time ? zonedToUtcIso(day, time, tz) : null,
          timezone: tz,
        });
      }
      if (kind === "note") return api.post("/notes", { title: t, body });
      if (!day || !time) throw new Error("Informe data e hora do lembrete.");
      return api.post("/reminders", { subject: t, schedule_at: zonedToUtcIso(day, time, tz), timezone: tz, channels: ["in_app", "web_push"] });
    },
    onSuccess: () => {
      toast(kind === "task" ? "Tarefa criada." : kind === "note" ? "Nota salva." : "Lembrete agendado.");
      void qc.invalidateQueries();
      reset();
      onClose();
    },
    onError: (err) => setError(errorMessage(err)),
  });

  const submit = (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    save.mutate();
  };

  return (
    <Dialog open={open} title="Captura rápida" onClose={onClose}>
      <Tabs
        label="Tipo"
        value={kind}
        onChange={(k) => {
          setKind(k);
          setError(null);
        }}
        options={[
          { value: "task", label: "Tarefa" },
          { value: "note", label: "Nota" },
          { value: "reminder", label: "Lembrete" },
        ]}
      />
      <form onSubmit={submit} noValidate>
        <Field label={kind === "reminder" ? "Assunto" : "Título"}>
          {(id) => <input id={id} className="input" value={title} maxLength={300} onChange={(e) => setTitle(e.target.value)} required autoFocus />}
        </Field>
        {kind !== "reminder" ? (
          <Field label={kind === "note" ? "Texto" : "Detalhes (opcional)"}>
            {(id) => <textarea id={id} className="input min-h-24" value={body} onChange={(e) => setBody(e.target.value)} />}
          </Field>
        ) : null}
        {kind !== "note" ? (
          <div className="grid grid-cols-2 gap-3">
            <Field label="Data" hint={kind === "task" ? "Opcional" : undefined}>
              {(id) => <input id={id} type="date" className="input" value={day} min={kind === "reminder" ? todayIn(tz) : undefined} onChange={(e) => setDay(e.target.value)} />}
            </Field>
            <Field label="Hora" hint={kind === "task" ? "Sem hora = dia inteiro" : undefined}>
              {(id) => <input id={id} type="time" className="input" value={time} onChange={(e) => setTime(e.target.value)} />}
            </Field>
          </div>
        ) : null}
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
            {save.isPending ? "Salvando…" : "Salvar"}
          </button>
        </div>
      </form>
    </Dialog>
  );
}
