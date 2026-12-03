"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useEffect, useState } from "react";

import { Empty, ErrorState, Loading, PageHeader } from "@/components/ui";
import { api } from "@/lib/api";
import { useTz } from "@/lib/auth";
import { formatDateTime } from "@/lib/time";
import type { SearchOut } from "@/lib/types";

const TYPES = [
  { value: "tasks", label: "Tarefas" },
  { value: "notes", label: "Notas" },
  { value: "events", label: "Eventos" },
  { value: "messages", label: "Mensagens" },
  { value: "obligations", label: "Pendências" },
  { value: "contacts", label: "Contatos" },
];
const TYPE_LABEL: Record<string, string> = { task: "Tarefa", note: "Nota", event: "Evento", message: "Mensagem", obligation: "Pendência", contact: "Contato", project: "Projeto" };

const SEMANTIC_NOTE: Record<"disabled" | "active" | "unavailable", string> = {
  active: " e por significado",
  disabled: " (busca por significado não habilitada nesta instalação)",
  unavailable: " (busca por significado indisponível agora; resultados só por texto)",
};

export default function SearchPage() {
  const tz = useTz();
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const [types, setTypes] = useState<string[]>([]);

  useEffect(() => {
    const id = window.setTimeout(() => setQuery(q.trim()), 350);
    return () => window.clearTimeout(id);
  }, [q]);

  const res = useQuery({
    queryKey: ["search", query, types.join(",")],
    queryFn: () => api.get<SearchOut>("/search", { q: query, types: types.join(",") || undefined }),
    enabled: query.length >= 2,
  });

  return (
    <>
      <PageHeader title="Busca" subtitle="Procura em tarefas, notas, agenda, pendências, contatos e conversas autorizadas." />
      <label htmlFor="global-search" className="sr-only">
        Termo de busca
      </label>
      <input id="global-search" type="search" className="input mb-3" placeholder="Digite pelo menos 2 letras" value={q} onChange={(e) => setQ(e.target.value)} autoFocus />
      <fieldset className="mb-4 flex flex-wrap gap-2">
        <legend className="sr-only">Filtrar por origem</legend>
        {TYPES.map((t) => {
          const on = types.includes(t.value);
          return (
            <label key={t.value} className={`chip min-h-9 cursor-pointer px-3 ${on ? "border-[var(--color-brand)] bg-[var(--color-accent-soft)] text-[var(--color-brand)]" : ""}`}>
              <input type="checkbox" className="sr-only" checked={on} onChange={() => setTypes((prev) => (on ? prev.filter((x) => x !== t.value) : [...prev, t.value]))} />
              {t.label}
            </label>
          );
        })}
      </fieldset>
      {query.length < 2 ? (
        <p className="muted text-sm">Os resultados aparecem enquanto você digita.</p>
      ) : res.isPending ? (
        <Loading label="Buscando…" />
      ) : res.isError ? (
        <ErrorState error={res.error} onRetry={() => void res.refetch()} />
      ) : res.data.items.length ? (
        <>
          <ul className="space-y-2">
            {res.data.items.map((h) => (
              <li key={`${h.type}-${h.id}`}>
                <Link href={h.link} className="card block p-3 hover:border-[var(--color-accent)]">
                  <span className="flex items-center gap-2 text-xs">
                    <span className="chip">{TYPE_LABEL[h.type] ?? h.type}</span>
                    {h.match === "semantic" ? <span className="chip">por significado</span> : null}
                    {h.occurred_at ? <span className="muted">{formatDateTime(h.occurred_at, tz)}</span> : null}
                  </span>
                  <span className="mt-1 block font-medium">{h.title}</span>
                  {h.snippet ? <span className="muted mt-0.5 block whitespace-pre-wrap break-words text-sm">{h.snippet}</span> : null}
                </Link>
              </li>
            ))}
          </ul>
          <p className="muted mt-3 text-xs">
            Busca textual{SEMANTIC_NOTE[res.data.semantic_status]}. Mensagens verificadas: até {res.data.message_scan_limit} mais recentes.
          </p>
        </>
      ) : (
        <Empty title="Nada encontrado">Tente outro termo ou remova filtros.</Empty>
      )}
    </>
  );
}
