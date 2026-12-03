"use client";

import { Field } from "./ui";

const PRESETS: { value: string; label: string }[] = [
  { value: "", label: "Não repete" },
  { value: "FREQ=DAILY", label: "Todo dia" },
  { value: "FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR", label: "Dias úteis (seg–sex)" },
  { value: "FREQ=WEEKLY", label: "Toda semana" },
  { value: "FREQ=WEEKLY;INTERVAL=2", label: "A cada 2 semanas" },
  { value: "FREQ=MONTHLY", label: "Todo mês" },
];

export function describeRule(rule: string | null | undefined): string {
  if (!rule) return "";
  const preset = PRESETS.find((p) => p.value === rule);
  if (preset) return preset.label;
  return "Repetição personalizada";
}

/** Recurrence picker that only emits the RRULE subset accepted by the server. */
export function RecurrenceField({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  const isPreset = PRESETS.some((p) => p.value === value);
  return (
    <>
      <Field label="Repetição">
        {(id) => (
          <select id={id} className="input" value={isPreset ? value : "custom"} onChange={(e) => onChange(e.target.value === "custom" ? "FREQ=WEEKLY;BYDAY=MO" : e.target.value)}>
            {PRESETS.map((p) => (
              <option key={p.value} value={p.value}>
                {p.label}
              </option>
            ))}
            <option value="custom">Personalizada (RRULE)</option>
          </select>
        )}
      </Field>
      {!isPreset ? (
        <Field label="Regra" hint="Ex.: FREQ=WEEKLY;BYDAY=MO,WE;COUNT=10 — suporta FREQ, INTERVAL, BYDAY, COUNT e UNTIL.">
          {(id) => <input id={id} className="input font-mono text-sm" value={value} onChange={(e) => onChange(e.target.value.toUpperCase())} />}
        </Field>
      ) : null}
    </>
  );
}
