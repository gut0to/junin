"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Trash2 } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";

import { MemoryGraphView } from "@/components/memory-graph";
import { type LinkIndex, MemoryMarkdown } from "@/components/memory-markdown";
import { KIND_LABEL, type Kind, MemoryStatus, ORIGIN_LABEL } from "@/components/memory-meta";
import { useToast } from "@/components/toast";
import { ConfirmDialog, ErrorState, Field, Loading, PageHeader } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import { useTz } from "@/lib/auth";
import { formatDateTime } from "@/lib/time";
import type { Memory, MemoryDetail } from "@/lib/types";

type LinkType = "supports" | "contradicts" | "depends_on" | "related_to";
const LINK_TYPES: { value: LinkType; label: string }[] = [
  { value: "related_to", label: "relacionada a" },
  { value: "supports", label: "apoia" },
  { value: "depends_on", label: "depende de" },
  { value: "contradicts", label: "contradiz" },
];

function Editor({ m, onDone }: { m: Memory; onDone: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [title, setTitle] = useState(m.title);
  const [body, setBody] = useState(m.body);
  const [kind, setKind] = useState<Kind>(m.kind);
  const [tags, setTags] = useState(m.tags.join(", "));
  const save = useMutation({
    mutationFn: () =>
      api.patch<Memory>(`/memory/${m.id}`, {
        version: m.version,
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
      toast("Memória atualizada.");
      onDone();
    },
    onError: (err) => toast(errorMessage(err), "error"),
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (title.trim() && body.trim()) save.mutate();
  };
  return (
    <form onSubmit={submit} className="card space-y-3 p-3">
      <Field label="Título">{(id) => <input id={id} className="input" maxLength={200} value={title} onChange={(e) => setTitle(e.target.value)} />}</Field>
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
      <Field label="Texto">{(id) => <textarea id={id} className="input min-h-40" maxLength={8000} value={body} onChange={(e) => setBody(e.target.value)} />}</Field>
      <Field label="Tags">{(id) => <input id={id} className="input" value={tags} onChange={(e) => setTags(e.target.value)} />}</Field>
      <div className="flex justify-end gap-2">
        <button type="button" className="btn btn-ghost" onClick={onDone}>
          Cancelar
        </button>
        <button type="submit" className="btn btn-primary" disabled={save.isPending}>
          Salvar
        </button>
      </div>
    </form>
  );
}

function AddLink({ m }: { m: Memory }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [q, setQ] = useState("");
  const [target, setTarget] = useState("");
  const [type, setType] = useState<LinkType>("related_to");
  const [rationale, setRationale] = useState("");
  const options = useQuery({ queryKey: ["memory", "list", { q: q.trim() || undefined }], queryFn: () => api.get<Memory[]>("/memory", { q: q.trim() || undefined, limit: 20 }) });
  const add = useMutation({
    mutationFn: () => api.post(`/memory/${m.id}/links`, { target_id: target, type, rationale: rationale.trim() || null }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["memory"] });
      setTarget("");
      setRationale("");
      toast("Relação criada.");
    },
    onError: (err) => toast(errorMessage(err), "error"),
  });
  return (
    <form
      className="space-y-2"
      onSubmit={(e) => {
        e.preventDefault();
        if (target) add.mutate();
      }}
    >
      <div className="flex flex-wrap gap-2">
        <label htmlFor="link-type" className="sr-only">
          Tipo de relação
        </label>
        <select id="link-type" className="input w-auto" value={type} onChange={(e) => setType(e.target.value as LinkType)}>
          {LINK_TYPES.map((t) => (
            <option key={t.value} value={t.value}>
              {t.label}
            </option>
          ))}
        </select>
        <label htmlFor="link-q" className="sr-only">
          Buscar memória de destino
        </label>
        <input id="link-q" className="input min-w-0 flex-1" placeholder="Buscar memória…" value={q} onChange={(e) => setQ(e.target.value)} />
      </div>
      <label htmlFor="link-target" className="sr-only">
        Memória de destino
      </label>
      <select id="link-target" className="input" value={target} onChange={(e) => setTarget(e.target.value)}>
        <option value="">Escolha a memória…</option>
        {(options.data ?? [])
          .filter((o) => o.id !== m.id)
          .map((o) => (
            <option key={o.id} value={o.id}>
              {o.title}
            </option>
          ))}
      </select>
      <label htmlFor="link-why" className="sr-only">
        Justificativa
      </label>
      <input id="link-why" className="input" maxLength={300} placeholder="Por quê? (opcional)" value={rationale} onChange={(e) => setRationale(e.target.value)} />
      <button type="submit" className="btn btn-ghost" disabled={!target || add.isPending}>
        Ligar memórias
      </button>
    </form>
  );
}

export default function MemoryDetailPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const tz = useTz();
  const qc = useQueryClient();
  const toast = useToast();
  const [editing, setEditing] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const q = useQuery({ queryKey: ["memory", "detail", id], queryFn: () => api.get<MemoryDetail>(`/memory/${id}`) });
  const invalidate = () => void qc.invalidateQueries({ queryKey: ["memory"] });
  const review = useMutation({
    mutationFn: (status: "confirmed" | "rejected" | "inferred") => api.patch<Memory>(`/memory/${id}`, { version: q.data?.memory.version, status }),
    onSuccess: invalidate,
    onError: (err) => toast(errorMessage(err), "error"),
  });
  const unlink = useMutation({
    mutationFn: (linkId: string) => api.del(`/memory/${id}/links/${linkId}`),
    onSuccess: invalidate,
    onError: (err) => toast(errorMessage(err), "error"),
  });
  const remove = useMutation({
    mutationFn: () => api.del(`/memory/${id}`),
    onSuccess: () => {
      invalidate();
      toast("Memória excluída.");
      router.push("/memory");
    },
    onError: (err) => toast(errorMessage(err), "error"),
  });
  if (q.isPending) return <Loading />;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => void q.refetch()} />;
  const d = q.data;
  const m = d.memory;
  const links: LinkIndex = new Map(d.wikilinks.map((w) => [w.title.toLowerCase(), w.id ?? null]));
  const edges = [...d.outgoing.map((e) => ({ ...e, dir: "out" as const })), ...d.incoming.map((e) => ({ ...e, dir: "in" as const }))];
  return (
    <>
      <Link href="/memory" className="muted mb-2 inline-flex items-center gap-1 text-sm">
        <ArrowLeft aria-hidden className="h-4 w-4" /> Memória
      </Link>
      <PageHeader
        title={m.title}
        subtitle={
          <span className="flex flex-wrap items-center gap-2">
            <span className="chip">{KIND_LABEL[m.kind]}</span>
            <MemoryStatus m={m} />
            <span>
              por {ORIGIN_LABEL[m.origin] ?? m.origin} · atualizada {formatDateTime(m.updated_at, tz)}
            </span>
          </span>
        }
        actions={
          <>
            {m.status === "inferred" ? (
              <>
                <button type="button" className="btn btn-primary" onClick={() => review.mutate("confirmed")}>
                  Confirmar
                </button>
                <button type="button" className="btn btn-ghost" onClick={() => review.mutate("rejected")}>
                  Rejeitar
                </button>
              </>
            ) : m.status === "rejected" ? (
              <button type="button" className="btn btn-ghost" onClick={() => review.mutate("inferred")}>
                Reabrir
              </button>
            ) : null}
            {m.status !== "superseded" ? (
              <button type="button" className="btn btn-ghost" onClick={() => setEditing((v) => !v)}>
                {editing ? "Fechar edição" : "Editar"}
              </button>
            ) : null}
            <button type="button" className="btn btn-ghost" aria-label="Excluir memória" onClick={() => setConfirmDelete(true)}>
              <Trash2 aria-hidden className="h-4 w-4" />
            </button>
          </>
        }
      />
      {m.status === "inferred" ? (
        <p role="note" className="mb-3 rounded-lg border border-[var(--color-warn)] p-2 text-sm">
          Hipótese anotada por {ORIGIN_LABEL[m.origin] ?? m.origin}. Ela só passa a valer como fato depois que você confirmar.
          {m.supersedes_id ? " Ao confirmar, a memória anterior será substituída." : ""}
        </p>
      ) : null}
      {m.status === "superseded" ? <p className="muted mb-3 text-sm">Esta versão foi substituída. Veja o histórico abaixo.</p> : null}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-[minmax(0,1fr)_320px]">
        <div className="min-w-0 space-y-4">
          {editing ? <Editor key={m.version} m={m} onDone={() => setEditing(false)} /> : <article className="card p-4"><MemoryMarkdown body={m.body} links={links} /></article>}
          {m.tags.length ? (
            <p className="flex flex-wrap gap-1 text-xs">
              {m.tags.map((t) => (
                <span key={t} className="chip">
                  #{t}
                </span>
              ))}
            </p>
          ) : null}
          <section aria-labelledby="graph-h">
            <h2 id="graph-h" className="mb-2 font-semibold">
              Vizinhança no grafo
            </h2>
            <MemoryGraphView center={m.id} />
          </section>
        </div>
        <aside className="space-y-4" aria-label="Ligações da memória">
          <section className="card p-3">
            <h2 className="mb-2 font-semibold">Relações</h2>
            {edges.length ? (
              <ul className="space-y-2 text-sm">
                {edges.map((e) => (
                  <li key={e.id} className="flex items-start gap-2">
                    <span className="min-w-0 flex-1">
                      {e.dir === "out" ? e.label : `${e.label} (de)`}{" "}
                      {e.memory.id ? (
                        <Link href={`/memory/${e.memory.id}`} className="font-medium underline">
                          {e.memory.title ?? "memória"}
                        </Link>
                      ) : (
                        <span className="muted">memória removida</span>
                      )}
                      {e.rationale ? <span className="muted block text-xs">{e.rationale}</span> : null}
                    </span>
                    <button type="button" className="btn btn-ghost" aria-label={`Remover relação com ${e.memory.title ?? "memória"}`} onClick={() => unlink.mutate(e.id)}>
                      <Trash2 aria-hidden className="h-4 w-4" />
                    </button>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="muted text-sm">Nenhuma relação declarada.</p>
            )}
            {m.status !== "superseded" ? (
              <div className="mt-3 border-t border-[var(--border)] pt-3">
                <AddLink m={m} />
              </div>
            ) : null}
          </section>
          <section className="card p-3">
            <h2 className="mb-2 font-semibold">Citada por (backlinks)</h2>
            {d.backlinks.length ? (
              <ul className="space-y-1 text-sm">
                {d.backlinks.map((b) => (
                  <li key={b.id}>
                    <Link href={`/memory/${b.id}`} className="underline">
                      {b.title}
                    </Link>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="muted text-sm">Nenhuma memória cita [[{m.title}]].</p>
            )}
          </section>
          {d.history.length > 1 ? (
            <section className="card p-3">
              <h2 className="mb-2 font-semibold">Histórico</h2>
              <ol className="space-y-1 text-sm">
                {d.history.map((h) => (
                  <li key={h.id} className="flex flex-wrap items-center gap-2">
                    {h.id === m.id ? <span className="font-medium">{h.title}</span> : <Link href={`/memory/${h.id}`} className="underline">{h.title}</Link>}
                    <MemoryStatus m={h} />
                  </li>
                ))}
              </ol>
            </section>
          ) : null}
          {d.evidence.length ? (
            <section className="card p-3">
              <h2 className="mb-2 font-semibold">Origem</h2>
              <ul className="space-y-2 text-sm">
                {d.evidence.map((e, i) => (
                  <li key={i}>
                    <q className="break-words">{e.excerpt}</q>
                    {e.source_timestamp ? <span className="muted block text-xs">{formatDateTime(e.source_timestamp, tz)}</span> : null}
                  </li>
                ))}
              </ul>
            </section>
          ) : null}
        </aside>
      </div>
      <ConfirmDialog
        open={confirmDelete}
        title="Excluir memória?"
        confirmLabel="Excluir"
        danger
        message="A memória e as relações dela serão apagadas. Isso não pode ser desfeito."
        busy={remove.isPending}
        onClose={() => setConfirmDelete(false)}
        onConfirm={() => {
          setConfirmDelete(false);
          remove.mutate();
        }}
      />
    </>
  );
}
