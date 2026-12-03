"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, Plus } from "lucide-react";
import Link from "next/link";
import { type FormEvent, useState } from "react";

import { MemoryGraphView } from "@/components/memory-graph";
import { useReauth } from "@/components/reauth";
import { useToast } from "@/components/toast";
import { KIND_LABEL, type Kind, MemoryStatus, ORIGIN_LABEL } from "@/components/memory-meta";
import { Dialog, Empty, ErrorState, Field, Loading, PageHeader, Tabs } from "@/components/ui";
import { ApiError, api, errorMessage, requestBlob } from "@/lib/api";
import { relativeFromNow } from "@/lib/time";
import type { Memory, MemoryCounts } from "@/lib/types";

type View = "active" | "review" | "graph";
function NewMemory({ open, onClose }: { open: boolean; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [kind, setKind] = useState<Kind>("fact");
  const [tags, setTags] = useState("");
  const [error, setError] = useState<string | null>(null);
  const save = useMutation({
    mutationFn: () =>
      api.post<Memory>("/memory", {
        title: title.trim(),
        body: body.trim(),
        kind,
        tags: tags
          .split(",")
          .map((t) => t.trim())
          .filter(Boolean),
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["memory"] });
      toast("Memória salva.");
      setTitle("");
      setBody("");
      setTags("");
      onClose();
    },
    onError: (err) => setError(errorMessage(err)),
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    if (!title.trim() || !body.trim()) return setError("Título e texto são obrigatórios.");
    save.mutate();
  };
  return (
    <Dialog open={open} title="Nova memória" onClose={onClose}>
      <form onSubmit={submit} className="space-y-3">
        <Field label="Título" hint="Como o nome de uma nota. Outras memórias podem citar com [[Título]].">
          {(id) => <input id={id} className="input" maxLength={200} value={title} onChange={(e) => setTitle(e.target.value)} />}
        </Field>
        <Field label="Tipo">
          {(id) => (
            <select id={id} className="input" value={kind} onChange={(e) => setKind(e.target.value as Kind)}>
              {Object.entries(KIND_LABEL).map(([v, l]) => (
                <option key={v} value={v}>
                  {l}
                </option>
              ))}
            </select>
          )}
        </Field>
        <Field label="Texto" hint="Markdown simples: listas com “-”, **negrito** e [[links]] para outras memórias.">
          {(id) => <textarea id={id} className="input min-h-32" maxLength={8000} value={body} onChange={(e) => setBody(e.target.value)} />}
        </Field>
        <Field label="Tags" hint="Separadas por vírgula.">
          {(id) => <input id={id} className="input" value={tags} onChange={(e) => setTags(e.target.value)} />}
        </Field>
        {error ? (
          <p role="alert" className="text-sm text-[var(--color-danger)]">
            {error}
          </p>
        ) : null}
        <div className="flex justify-end gap-2">
          <button type="button" className="btn btn-ghost" onClick={onClose}>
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

function MemoryList({ status }: { status: "active" | "inferred" }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [q, setQ] = useState("");
  const [kind, setKind] = useState<Kind | "">("");
  const params = { q: q.trim() || undefined, kind: kind || undefined, status: status === "inferred" ? "inferred" : undefined };
  const list = useQuery({ queryKey: ["memory", "list", params], queryFn: () => api.get<Memory[]>("/memory", params) });
  const review = useMutation({
    mutationFn: (m: { id: string; version: number; status: "confirmed" | "rejected" }) => api.patch<Memory>(`/memory/${m.id}`, { version: m.version, status: m.status }),
    onSuccess: (m) => {
      void qc.invalidateQueries({ queryKey: ["memory"] });
      toast(m.status === "confirmed" ? "Memória confirmada." : "Memória rejeitada: não será usada.");
    },
    onError: (err) => toast(errorMessage(err), "error"),
  });
  return (
    <>
      <div className="mb-3 flex flex-wrap gap-2">
        <label htmlFor="memory-q" className="sr-only">
          Buscar memórias
        </label>
        <input id="memory-q" className="input min-w-0 flex-1" placeholder="Buscar memórias…" value={q} onChange={(e) => setQ(e.target.value)} />
        <label htmlFor="memory-kind" className="sr-only">
          Tipo
        </label>
        <select id="memory-kind" className="input w-auto" value={kind} onChange={(e) => setKind(e.target.value as Kind | "")}>
          <option value="">Todos os tipos</option>
          {Object.entries(KIND_LABEL).map(([v, l]) => (
            <option key={v} value={v}>
              {l}
            </option>
          ))}
        </select>
      </div>
      {list.isPending ? (
        <Loading />
      ) : list.isError ? (
        <ErrorState error={list.error} onRetry={() => void list.refetch()} />
      ) : list.data.length ? (
        <ul className="space-y-2">
          {list.data.map((m) => (
            <li key={m.id} className="card p-3">
              <Link href={`/memory/${m.id}`} className="block hover:text-[var(--color-brand)]">
                <span className="flex flex-wrap items-center gap-2 text-xs">
                  <span className="chip">{KIND_LABEL[m.kind]}</span>
                  <MemoryStatus m={m} />
                  <span className="muted">
                    por {ORIGIN_LABEL[m.origin] ?? m.origin} · {relativeFromNow(m.updated_at)}
                  </span>
                </span>
                <span className="mt-1 block font-medium">{m.title}</span>
                <span className="muted mt-0.5 line-clamp-2 block break-words text-sm">{m.body}</span>
              </Link>
              {m.status === "inferred" ? (
                <div className="mt-2 flex gap-2">
                  <button type="button" className="btn btn-primary" onClick={() => review.mutate({ id: m.id, version: m.version, status: "confirmed" })}>
                    Confirmar
                  </button>
                  <button type="button" className="btn btn-ghost" onClick={() => review.mutate({ id: m.id, version: m.version, status: "rejected" })}>
                    Rejeitar
                  </button>
                </div>
              ) : null}
            </li>
          ))}
        </ul>
      ) : status === "inferred" ? (
        <Empty title="Nada para revisar">Quando o assistente ou o Grok Bot anotarem algo, aparece aqui para você confirmar.</Empty>
      ) : (
        <Empty title="Nenhuma memória">Crie uma memória, ou diga ao assistente “lembre que…”.</Empty>
      )}
    </>
  );
}

export default function MemoryPage() {
  const toast = useToast();
  const withReauth = useReauth();
  const [view, setView] = useState<View>("active");
  const [creating, setCreating] = useState(false);
  const [exporting, setExporting] = useState(false);
  const counts = useQuery({ queryKey: ["memory", "counts"], queryFn: () => api.get<MemoryCounts>("/memory/counts") });
  const exportVault = async () => {
    setExporting(true);
    try {
      const blob = await withReauth(() => requestBlob("/memory/export"));
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `junin-memorias-${new Date().toISOString().slice(0, 10)}.zip`;
      a.click();
      URL.revokeObjectURL(url);
      toast("Vault gerado. Descompacte e abra a pasta no Obsidian.");
    } catch (err) {
      if (!(err instanceof ApiError && err.code === "reauth_cancelled")) toast(errorMessage(err), "error");
    } finally {
      setExporting(false);
    }
  };
  return (
    <>
      <PageHeader
        title="Memória"
        subtitle="O que o Junin lembra: notas ligadas como no Obsidian. O que a IA anota fica como hipótese até você confirmar."
        actions={
          <>
            <button type="button" className="btn btn-ghost" onClick={() => void exportVault()} disabled={exporting}>
              <Download aria-hidden className="h-4 w-4" /> Exportar para Obsidian
            </button>
            <button type="button" className="btn btn-primary" onClick={() => setCreating(true)}>
              <Plus aria-hidden className="h-4 w-4" /> Nova memória
            </button>
          </>
        }
      />
      <Tabs
        label="Visão da memória"
        value={view}
        onChange={setView}
        options={[
          { value: "active", label: "Memórias", count: counts.data?.confirmed },
          { value: "review", label: "A revisar", count: counts.data?.inferred },
          { value: "graph", label: "Grafo" },
        ]}
      />
      <div className="mt-3">{view === "graph" ? <MemoryGraphView /> : <MemoryList key={view} status={view === "review" ? "inferred" : "active"} />}</div>
      <NewMemory open={creating} onClose={() => setCreating(false)} />
    </>
  );
}
