"use client";

import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { History, Pin, PinOff, Plus } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { type FormEvent, Suspense, useEffect, useState } from "react";

import { useToast } from "@/components/toast";
import { ConfirmDialog, Dialog, Empty, ErrorState, Field, LoadMore, Loading, PageHeader, Tabs } from "@/components/ui";
import { ApiError, api, errorMessage } from "@/lib/api";
import { useTz } from "@/lib/auth";
import { formatDateTime } from "@/lib/time";
import type { Note, NotePage, Revision } from "@/lib/types";

function useInvalidateNotes() {
  const qc = useQueryClient();
  return () => void qc.invalidateQueries({ queryKey: ["notes"] });
}

function Revisions({ note }: { note: Note }) {
  const tz = useTz();
  const q = useQuery({ queryKey: ["notes", "revisions", note.id], queryFn: () => api.get<Revision[]>(`/notes/${note.id}/revisions`) });
  if (q.isPending) return <Loading />;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => void q.refetch()} />;
  if (!q.data.length) return <p className="muted text-sm">Sem versões anteriores.</p>;
  return (
    <ul className="space-y-2">
      {q.data.map((r) => (
        <li key={r.id} className="rounded-lg border border-[var(--border)] p-2 text-sm">
          <p className="muted text-xs">
            Versão {r.note_version} · {formatDateTime(r.created_at, tz)}
          </p>
          <p className="font-medium">{r.title}</p>
          <p className="whitespace-pre-wrap break-words">{r.body}</p>
        </li>
      ))}
    </ul>
  );
}

function NoteEditor({ note, onClose }: { note: Note | null; onClose: () => void }) {
  const toast = useToast();
  const invalidate = useInvalidateNotes();
  const [title, setTitle] = useState(note?.title ?? "");
  const [body, setBody] = useState(note?.body ?? "");
  const [tags, setTags] = useState(note?.tags.join(", ") ?? "");
  const [pinned, setPinned] = useState(note?.pinned ?? false);
  const [showHistory, setShowHistory] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const trashed = Boolean(note?.deleted_at);

  const save = useMutation({
    mutationFn: () => {
      if (!title.trim()) throw new Error("O título é obrigatório.");
      const payload = {
        title: title.trim(),
        body,
        pinned,
        tags: tags
          .split(",")
          .map((t) => t.trim().replace(/^#/, ""))
          .filter(Boolean),
      };
      return note ? api.patch(`/notes/${note.id}`, { version: note.version, ...payload }) : api.post("/notes", payload);
    },
    onSuccess: () => {
      toast("Nota salva.");
      invalidate();
      onClose();
    },
    onError: (err) => setError(err instanceof ApiError && err.status === 409 ? "Esta nota mudou em outro lugar. Reabra para ver a versão atual (a anterior fica no histórico)." : errorMessage(err)),
  });

  const submit = (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    save.mutate();
  };

  return (
    <Dialog open title={note ? (trashed ? "Nota na lixeira" : "Editar nota") : "Nova nota"} onClose={onClose} wide>
      <form onSubmit={submit} noValidate>
        <Field label="Título">{(id) => <input id={id} className="input" value={title} maxLength={300} disabled={trashed} onChange={(e) => setTitle(e.target.value)} />}</Field>
        <Field label="Texto" hint="Texto simples; links e HTML não são executados.">
          {(id) => <textarea id={id} className="input min-h-48 font-[inherit]" value={body} disabled={trashed} onChange={(e) => setBody(e.target.value)} />}
        </Field>
        <Field label="Etiquetas" hint="Separe por vírgulas">
          {(id) => <input id={id} className="input" value={tags} disabled={trashed} onChange={(e) => setTags(e.target.value)} />}
        </Field>
        <label className="mb-3 flex min-h-11 items-center gap-3 text-sm font-medium">
          <input type="checkbox" className="h-5 w-5" checked={pinned} disabled={trashed} onChange={(e) => setPinned(e.target.checked)} /> Fixar no topo
        </label>
        {error ? (
          <p role="alert" className="mb-3 text-sm font-medium text-[var(--color-urgent)]">
            {error}
          </p>
        ) : null}
        <div className="flex flex-wrap justify-between gap-2">
          {note ? (
            <button type="button" className="btn btn-ghost" aria-expanded={showHistory} onClick={() => setShowHistory((v) => !v)}>
              <History aria-hidden className="h-4 w-4" /> Histórico
            </button>
          ) : (
            <span />
          )}
          <div className="flex gap-2">
            <button type="button" className="btn btn-secondary" onClick={onClose}>
              {trashed ? "Fechar" : "Cancelar"}
            </button>
            {!trashed ? (
              <button type="submit" className="btn btn-primary" disabled={save.isPending}>
                Salvar
              </button>
            ) : null}
          </div>
        </div>
      </form>
      {showHistory && note ? (
        <div className="mt-4 border-t border-[var(--border)] pt-3">
          <Revisions note={note} />
        </div>
      ) : null}
    </Dialog>
  );
}

function NotesInner() {
  const tz = useTz();
  const toast = useToast();
  const router = useRouter();
  const params = useSearchParams();
  const openId = params.get("open");
  const invalidate = useInvalidateNotes();
  const [view, setView] = useState<"notes" | "trash">("notes");
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const [tag, setTag] = useState("");
  const [editing, setEditing] = useState<Note | null | "new">(null);
  const [purging, setPurging] = useState<Note | null>(null);

  useEffect(() => {
    const id = window.setTimeout(() => setQuery(q.trim()), 300);
    return () => window.clearTimeout(id);
  }, [q]);

  useEffect(() => {
    if (!openId) return;
    api
      .get<Note>(`/notes/${openId}`)
      .then(setEditing)
      .catch((err: unknown) => toast(errorMessage(err), "error"));
    router.replace("/notes", { scroll: false });
  }, [openId, router, toast]);

  const tags = useQuery({ queryKey: ["notes", "tags"], queryFn: () => api.get<string[]>("/notes/tags") });
  const notes = useInfiniteQuery({
    queryKey: ["notes", view, query, tag],
    queryFn: ({ pageParam }) => api.get<NotePage>("/notes", { q: query || undefined, tag: tag || undefined, trash: view === "trash", cursor: pageParam, limit: 30 }),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (last) => last.next_cursor ?? undefined,
  });

  const pin = useMutation({
    mutationFn: (n: Note) => api.patch(`/notes/${n.id}`, { version: n.version, pinned: !n.pinned }),
    onSuccess: invalidate,
    onError: (err) => toast(errorMessage(err), "error"),
  });
  const trash = useMutation({
    mutationFn: (n: Note) => api.del(`/notes/${n.id}`),
    onSuccess: () => {
      toast("Nota movida para a lixeira.");
      invalidate();
    },
    onError: (err) => toast(errorMessage(err), "error"),
  });
  const restore = useMutation({
    mutationFn: (n: Note) => api.post(`/notes/${n.id}/restore`),
    onSuccess: () => {
      toast("Nota restaurada.");
      invalidate();
    },
    onError: (err) => toast(errorMessage(err), "error"),
  });
  const purge = useMutation({
    mutationFn: (n: Note) => api.del(`/notes/${n.id}`, { purge: true }),
    onSuccess: () => {
      setPurging(null);
      toast("Nota excluída definitivamente.");
      invalidate();
    },
    onError: (err) => toast(errorMessage(err), "error"),
  });

  const items = notes.data?.pages.flatMap((p) => p.items) ?? [];
  const sorted = [...items].sort((a, b) => Number(b.pinned) - Number(a.pinned));

  return (
    <>
      <PageHeader
        title="Notas"
        actions={
          <button type="button" className="btn btn-primary" onClick={() => setEditing("new")}>
            <Plus aria-hidden className="h-4 w-4" /> Nota
          </button>
        }
      />
      <Tabs
        label="Notas ou lixeira"
        value={view}
        onChange={setView}
        options={[
          { value: "notes", label: "Notas" },
          { value: "trash", label: "Lixeira" },
        ]}
      />
      <div className="mb-3 grid grid-cols-1 gap-2 sm:grid-cols-2">
        <div>
          <label htmlFor="note-search" className="sr-only">
            Buscar notas
          </label>
          <input id="note-search" type="search" className="input" placeholder="Buscar notas" value={q} onChange={(e) => setQ(e.target.value)} />
        </div>
        <div>
          <label htmlFor="note-tag" className="sr-only">
            Etiqueta
          </label>
          <select id="note-tag" className="input" value={tag} onChange={(e) => setTag(e.target.value)}>
            <option value="">Todas as etiquetas</option>
            {tags.data?.map((t) => (
              <option key={t} value={t}>
                #{t}
              </option>
            ))}
          </select>
        </div>
      </div>
      {notes.isPending ? (
        <Loading />
      ) : notes.isError ? (
        <ErrorState error={notes.error} onRetry={() => void notes.refetch()} />
      ) : sorted.length ? (
        <>
          <ul className="grid grid-cols-1 gap-2 sm:grid-cols-2">
            {sorted.map((n) => (
              <li key={n.id} className="card flex flex-col p-3">
                <button type="button" className="min-w-0 flex-1 text-left" onClick={() => setEditing(n)}>
                  <p className="flex items-center gap-1 font-semibold">
                    {n.pinned ? <Pin aria-label="Fixada" className="h-4 w-4 text-[var(--color-brand)]" /> : null}
                    <span className="truncate">{n.title}</span>
                  </p>
                  <p className="muted mt-1 line-clamp-3 whitespace-pre-wrap break-words text-sm">{n.body}</p>
                </button>
                <div className="mt-2 flex flex-wrap items-center gap-1 text-xs">
                  {n.tags.map((t) => (
                    <span key={t} className="chip">
                      #{t}
                    </span>
                  ))}
                  <span className="muted ml-auto">{formatDateTime(n.updated_at, tz)}</span>
                </div>
                <div className="mt-1 flex justify-end gap-1">
                  {view === "notes" ? (
                    <>
                      <button type="button" className="btn btn-ghost" aria-label={n.pinned ? `Desafixar ${n.title}` : `Fixar ${n.title}`} onClick={() => pin.mutate(n)}>
                        {n.pinned ? <PinOff aria-hidden className="h-4 w-4" /> : <Pin aria-hidden className="h-4 w-4" />}
                      </button>
                      <button type="button" className="btn btn-ghost" onClick={() => trash.mutate(n)}>
                        Lixeira
                      </button>
                    </>
                  ) : (
                    <>
                      <button type="button" className="btn btn-ghost" onClick={() => restore.mutate(n)}>
                        Restaurar
                      </button>
                      <button type="button" className="btn btn-ghost text-[var(--color-urgent)]" onClick={() => setPurging(n)}>
                        Excluir de vez
                      </button>
                    </>
                  )}
                </div>
              </li>
            ))}
          </ul>
          <LoadMore hasMore={Boolean(notes.hasNextPage)} loading={notes.isFetchingNextPage} onClick={() => void notes.fetchNextPage()} />
        </>
      ) : (
        <Empty title={view === "trash" ? "Lixeira vazia" : query || tag ? "Nenhuma nota encontrada" : "Nenhuma nota ainda"}>
          {view === "notes" && !query && !tag ? "Crie uma nota ou importe suas notas em Ajustes → Importar." : null}
        </Empty>
      )}
      {editing ? <NoteEditor key={editing === "new" ? "new" : `${editing.id}-${editing.version}`} note={editing === "new" ? null : editing} onClose={() => setEditing(null)} /> : null}
      <ConfirmDialog
        open={Boolean(purging)}
        title="Excluir definitivamente?"
        message={`“${purging?.title ?? ""}” e o histórico dela serão apagados. Não dá para desfazer.`}
        confirmLabel="Excluir de vez"
        danger
        busy={purge.isPending}
        onConfirm={() => purging && purge.mutate(purging)}
        onClose={() => setPurging(null)}
      />
    </>
  );
}

export default function NotesPage() {
  return (
    <Suspense fallback={<Loading />}>
      <NotesInner />
    </Suspense>
  );
}
