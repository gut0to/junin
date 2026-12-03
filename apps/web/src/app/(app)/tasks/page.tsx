"use client";

import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Pencil, Plus, Repeat, Trash2 } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { type FormEvent, Suspense, useEffect, useState } from "react";

import { RecurrenceField, describeRule } from "@/components/recurrence";
import { useToast } from "@/components/toast";
import { ConfirmDialog, Dialog, Empty, ErrorState, Field, LoadMore, Loading, PageHeader, Tabs } from "@/components/ui";
import { ApiError, api, errorMessage } from "@/lib/api";
import { useTz } from "@/lib/auth";
import { PRIORITY_LABEL } from "@/lib/labels";
import { dueLabel, utcToZoned, zonedToUtcIso } from "@/lib/time";
import type { Task, TaskList, TaskPage } from "@/lib/types";

type View = "today" | "upcoming" | "overdue" | "nodate" | "open" | "done";

function useInvalidateTasks() {
  const qc = useQueryClient();
  return () => {
    void qc.invalidateQueries({ queryKey: ["tasks"] });
    void qc.invalidateQueries({ queryKey: ["lists"] });
    void qc.invalidateQueries({ queryKey: ["dashboard"] });
  };
}

function TaskEditor({ task, lists, onClose }: { task: Task; lists: TaskList[]; onClose: () => void }) {
  const tz = useTz();
  const toast = useToast();
  const invalidate = useInvalidateTasks();
  const local = task.due_at ? utcToZoned(task.due_at, task.timezone || tz) : null;
  const [title, setTitle] = useState(task.title);
  const [description, setDescription] = useState(task.description ?? "");
  const [listId, setListId] = useState(task.list_id ?? "");
  const [priority, setPriority] = useState(task.priority);
  const [day, setDay] = useState(local?.day ?? task.due_date ?? "");
  const [time, setTime] = useState(local?.time ?? "");
  const [rule, setRule] = useState(task.recurrence_rule ?? "");
  const [tags, setTags] = useState(task.tags.join(", "));
  const [checklist, setChecklist] = useState(task.checklist?.map((c) => ({ text: c.text, done: c.done })) ?? []);
  const [newItem, setNewItem] = useState("");
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const save = useMutation({
    mutationFn: () => {
      if (!title.trim()) throw new Error("O título é obrigatório.");
      if (rule && !day) throw new Error("Tarefas recorrentes precisam de data.");
      return api.patch<Task>(`/tasks/${task.id}`, {
        version: task.version,
        title: title.trim(),
        description: description.trim() || null,
        list_id: listId || null,
        priority,
        due_at: day && time ? zonedToUtcIso(day, time, tz) : null,
        due_date: day && !time ? day : null,
        timezone: tz,
        recurrence_rule: rule || null,
        tags: tags
          .split(",")
          .map((t) => t.trim())
          .filter(Boolean),
        checklist,
      });
    },
    onSuccess: () => {
      toast("Tarefa salva.");
      invalidate();
      onClose();
    },
    onError: (err) => setError(err instanceof ApiError && err.status === 409 ? "Esta tarefa foi alterada em outro lugar. Feche e abra de novo para ver a versão atual." : errorMessage(err)),
  });
  const remove = useMutation({
    mutationFn: () => api.del(`/tasks/${task.id}`),
    onSuccess: () => {
      toast("Tarefa excluída.");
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
    <Dialog open title="Editar tarefa" onClose={onClose} wide>
      <form onSubmit={submit} noValidate>
        <Field label="Título">{(id) => <input id={id} className="input" value={title} maxLength={300} onChange={(e) => setTitle(e.target.value)} />}</Field>
        <Field label="Descrição">{(id) => <textarea id={id} className="input min-h-20" value={description} onChange={(e) => setDescription(e.target.value)} />}</Field>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <Field label="Lista">
            {(id) => (
              <select id={id} className="input" value={listId} onChange={(e) => setListId(e.target.value)}>
                <option value="">Sem lista</option>
                {lists.map((l) => (
                  <option key={l.id} value={l.id}>
                    {l.name}
                  </option>
                ))}
              </select>
            )}
          </Field>
          <Field label="Prioridade">
            {(id) => (
              <select id={id} className="input" value={priority} onChange={(e) => setPriority(e.target.value)}>
                {Object.entries(PRIORITY_LABEL).map(([v, l]) => (
                  <option key={v} value={v}>
                    {l}
                  </option>
                ))}
              </select>
            )}
          </Field>
          <Field label="Data">{(id) => <input id={id} type="date" className="input" value={day} onChange={(e) => setDay(e.target.value)} />}</Field>
          <Field label="Hora" hint="Vazio = dia inteiro">
            {(id) => <input id={id} type="time" className="input" value={time} disabled={!day} onChange={(e) => setTime(e.target.value)} />}
          </Field>
        </div>
        <RecurrenceField value={rule} onChange={setRule} />
        <Field label="Etiquetas" hint="Separe por vírgulas">
          {(id) => <input id={id} className="input" value={tags} onChange={(e) => setTags(e.target.value)} />}
        </Field>
        <fieldset className="mb-3">
          <legend className="label">Checklist</legend>
          <ul className="space-y-1">
            {checklist.map((c, i) => (
              <li key={i} className="flex min-h-11 items-center gap-2">
                <input
                  type="checkbox"
                  className="h-5 w-5"
                  checked={c.done}
                  aria-label={`Marcar ${c.text}`}
                  onChange={(e) => setChecklist((prev) => prev.map((x, j) => (j === i ? { ...x, done: e.target.checked } : x)))}
                />
                <span className={`flex-1 ${c.done ? "muted line-through" : ""}`}>{c.text}</span>
                <button type="button" className="btn btn-ghost" aria-label={`Remover ${c.text}`} onClick={() => setChecklist((prev) => prev.filter((_, j) => j !== i))}>
                  <Trash2 aria-hidden className="h-4 w-4" />
                </button>
              </li>
            ))}
          </ul>
          <div className="mt-1 flex gap-2">
            <label htmlFor="new-item" className="sr-only">
              Novo item
            </label>
            <input id="new-item" className="input" placeholder="Novo item" value={newItem} maxLength={300} onChange={(e) => setNewItem(e.target.value)} />
            <button
              type="button"
              className="btn btn-secondary"
              disabled={!newItem.trim()}
              onClick={() => {
                setChecklist((prev) => [...prev, { text: newItem.trim(), done: false }]);
                setNewItem("");
              }}
            >
              Adicionar
            </button>
          </div>
        </fieldset>
        {error ? (
          <p role="alert" className="mb-3 text-sm font-medium text-[var(--color-urgent)]">
            {error}
          </p>
        ) : null}
        <div className="flex flex-wrap justify-between gap-2">
          <button type="button" className="btn btn-ghost text-[var(--color-urgent)]" onClick={() => setConfirmDelete(true)}>
            <Trash2 aria-hidden className="h-4 w-4" /> Excluir
          </button>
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
        title="Excluir tarefa?"
        message={`“${task.title}” será excluída definitivamente.`}
        confirmLabel="Excluir"
        danger
        busy={remove.isPending}
        onConfirm={() => remove.mutate()}
        onClose={() => setConfirmDelete(false)}
      />
    </Dialog>
  );
}

function ListsManager({ lists, onClose }: { lists: TaskList[]; onClose: () => void }) {
  const toast = useToast();
  const invalidate = useInvalidateTasks();
  const [name, setName] = useState("");
  const [editing, setEditing] = useState<{ id: string; name: string; version: number } | null>(null);
  const [deleting, setDeleting] = useState<TaskList | null>(null);
  const create = useMutation({
    mutationFn: () => api.post("/lists", { name: name.trim() }),
    onSuccess: () => {
      setName("");
      invalidate();
    },
    onError: (err) => toast(errorMessage(err), "error"),
  });
  const rename = useMutation({
    mutationFn: (l: { id: string; name: string; version: number }) => api.patch(`/lists/${l.id}`, { version: l.version, name: l.name.trim() }),
    onSuccess: () => {
      setEditing(null);
      invalidate();
    },
    onError: (err) => toast(errorMessage(err), "error"),
  });
  const remove = useMutation({
    mutationFn: (id: string) => api.del(`/lists/${id}`),
    onSuccess: () => {
      setDeleting(null);
      toast("Lista excluída. As tarefas continuam, sem lista.");
      invalidate();
    },
    onError: (err) => toast(errorMessage(err), "error"),
  });
  return (
    <Dialog open title="Listas" onClose={onClose}>
      <form
        className="mb-4 flex gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          if (name.trim()) create.mutate();
        }}
      >
        <label htmlFor="list-name" className="sr-only">
          Nome da nova lista
        </label>
        <input id="list-name" className="input" placeholder="Nova lista" value={name} maxLength={120} onChange={(e) => setName(e.target.value)} />
        <button type="submit" className="btn btn-primary" disabled={!name.trim() || create.isPending}>
          Criar
        </button>
      </form>
      {lists.length ? (
        <ul className="divide-y divide-[var(--border)]">
          {lists.map((l) => (
            <li key={l.id} className="flex min-h-12 items-center gap-2">
              {editing?.id === l.id ? (
                <>
                  <label htmlFor={`ren-${l.id}`} className="sr-only">
                    Novo nome
                  </label>
                  <input id={`ren-${l.id}`} className="input" value={editing.name} onChange={(e) => setEditing({ ...editing, name: e.target.value })} />
                  <button type="button" className="btn btn-primary" disabled={!editing.name.trim()} onClick={() => rename.mutate(editing)}>
                    Salvar
                  </button>
                </>
              ) : (
                <>
                  <span className="flex-1">
                    {l.name} <span className="muted text-xs">({l.open_count ?? 0} abertas)</span>
                  </span>
                  <button type="button" className="btn btn-ghost" aria-label={`Renomear ${l.name}`} onClick={() => setEditing({ id: l.id, name: l.name, version: l.version })}>
                    <Pencil aria-hidden className="h-4 w-4" />
                  </button>
                  <button type="button" className="btn btn-ghost" aria-label={`Excluir ${l.name}`} onClick={() => setDeleting(l)}>
                    <Trash2 aria-hidden className="h-4 w-4" />
                  </button>
                </>
              )}
            </li>
          ))}
        </ul>
      ) : (
        <p className="muted text-sm">Nenhuma lista ainda.</p>
      )}
      <ConfirmDialog
        open={Boolean(deleting)}
        title="Excluir lista?"
        message={`A lista “${deleting?.name ?? ""}” será excluída. As tarefas dela não serão apagadas.`}
        confirmLabel="Excluir lista"
        danger
        busy={remove.isPending}
        onConfirm={() => deleting && remove.mutate(deleting.id)}
        onClose={() => setDeleting(null)}
      />
    </Dialog>
  );
}

function TaskRow({ t, onOpen }: { t: Task; onOpen: () => void }) {
  const tz = useTz();
  const toast = useToast();
  const invalidate = useInvalidateTasks();
  const toggle = useMutation({
    mutationFn: async (): Promise<Task | null> => {
      if (t.status === "done") {
        await api.post<Task>(`/tasks/${t.id}/reopen`, { version: t.version });
        return null;
      }
      const r = await api.post<{ next_occurrence: Task | null }>(`/tasks/${t.id}/complete`, { version: t.version });
      return r.next_occurrence;
    },
    onSuccess: (next) => {
      toast(t.status === "done" ? "Tarefa reaberta." : next ? `Concluída. Próxima: ${dueLabel(next, tz)}` : "Tarefa concluída.");
      invalidate();
    },
    onError: (err) => toast(errorMessage(err), "error"),
  });
  const doneCount = t.checklist?.filter((c) => c.done).length ?? 0;
  return (
    <li className="card flex items-start gap-3 p-3">
      <input
        type="checkbox"
        className="mt-1 h-5 w-5 shrink-0"
        checked={t.status === "done"}
        disabled={toggle.isPending}
        aria-label={t.status === "done" ? `Reabrir ${t.title}` : `Concluir ${t.title}`}
        onChange={() => toggle.mutate()}
      />
      <button type="button" className="min-w-0 flex-1 text-left" onClick={onOpen}>
        <span className={`block font-medium ${t.status === "done" ? "muted line-through" : ""}`}>{t.title}</span>
        <span className="mt-0.5 flex flex-wrap items-center gap-2 text-xs">
          {t.due_at || t.due_date ? <span className={t.overdue ? "font-semibold text-[var(--color-urgent)]" : "muted"}>{dueLabel(t, tz)}</span> : null}
          {t.recurrence_rule ? (
            <span className="muted inline-flex items-center gap-1">
              <Repeat aria-hidden className="h-3 w-3" /> {describeRule(t.recurrence_rule)}
            </span>
          ) : null}
          {t.priority === "high" || t.priority === "urgent" ? <span className="chip text-[var(--color-warn)]">{PRIORITY_LABEL[t.priority]}</span> : null}
          {t.checklist?.length ? (
            <span className="muted">
              {doneCount}/{t.checklist.length} itens
            </span>
          ) : null}
          {t.origin !== "manual" ? <span className="chip">{t.origin === "inferred" ? "Da conversa" : t.origin}</span> : null}
          {t.tags.map((tag) => (
            <span key={tag} className="chip">
              #{tag}
            </span>
          ))}
        </span>
      </button>
    </li>
  );
}

function TasksInner() {
  const tz = useTz();
  const router = useRouter();
  const params = useSearchParams();
  const toast = useToast();
  const invalidate = useInvalidateTasks();
  const [view, setView] = useState<View>("open");
  const [listId, setListId] = useState("");
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const [title, setTitle] = useState("");
  const [manageLists, setManageLists] = useState(false);
  const [editing, setEditing] = useState<Task | null>(null);

  const lists = useQuery({ queryKey: ["lists"], queryFn: () => api.get<TaskList[]>("/lists") });
  const tasks = useInfiniteQuery({
    queryKey: ["tasks", view, listId, query],
    queryFn: ({ pageParam }) => api.get<TaskPage>("/tasks", { view, list_id: listId || undefined, q: query || undefined, cursor: pageParam, limit: 50 }),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (last) => last.next_cursor ?? undefined,
  });

  const openId = params.get("open");
  useEffect(() => {
    if (!openId) return;
    api
      .get<Task>(`/tasks/${openId}`)
      .then(setEditing)
      .catch((err: unknown) => toast(errorMessage(err), "error"));
    router.replace("/tasks", { scroll: false });
  }, [openId, router, toast]);

  useEffect(() => {
    const id = window.setTimeout(() => setQuery(q.trim()), 300);
    return () => window.clearTimeout(id);
  }, [q]);

  const create = useMutation({
    mutationFn: () =>
      api.post<Task>("/tasks", {
        title: title.trim(),
        list_id: listId || null,
        timezone: tz,
        due_date: view === "today" ? utcToZoned(new Date().toISOString(), tz).day : null,
      }),
    onSuccess: () => {
      setTitle("");
      invalidate();
    },
    onError: (err) => toast(errorMessage(err), "error"),
  });

  const items = tasks.data?.pages.flatMap((p) => p.items) ?? [];
  return (
    <>
      <PageHeader
        title="Tarefas"
        actions={
          <button type="button" className="btn btn-secondary" onClick={() => setManageLists(true)}>
            Listas
          </button>
        }
      />
      <Tabs
        label="Visão"
        value={view}
        onChange={setView}
        options={[
          { value: "open", label: "Abertas" },
          { value: "today", label: "Hoje" },
          { value: "upcoming", label: "Próximas" },
          { value: "overdue", label: "Atrasadas" },
          { value: "nodate", label: "Sem data" },
          { value: "done", label: "Concluídas" },
        ]}
      />
      <div className="mb-3 grid grid-cols-1 gap-2 sm:grid-cols-2">
        <div>
          <label htmlFor="list-filter" className="sr-only">
            Lista
          </label>
          <select id="list-filter" className="input" value={listId} onChange={(e) => setListId(e.target.value)}>
            <option value="">Todas as listas</option>
            {lists.data?.map((l) => (
              <option key={l.id} value={l.id}>
                {l.name} ({l.open_count ?? 0})
              </option>
            ))}
          </select>
        </div>
        <div>
          <label htmlFor="task-search" className="sr-only">
            Buscar tarefas
          </label>
          <input id="task-search" type="search" className="input" placeholder="Buscar tarefas" value={q} onChange={(e) => setQ(e.target.value)} />
        </div>
      </div>
      {view !== "done" ? (
        <form
          className="mb-4 flex gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            if (title.trim()) create.mutate();
          }}
        >
          <label htmlFor="new-task" className="sr-only">
            Nova tarefa
          </label>
          <input id="new-task" className="input" placeholder={view === "today" ? "Nova tarefa para hoje" : "Nova tarefa"} value={title} maxLength={300} onChange={(e) => setTitle(e.target.value)} />
          <button type="submit" className="btn btn-primary" disabled={!title.trim() || create.isPending} aria-label="Adicionar tarefa">
            <Plus aria-hidden className="h-5 w-5" />
          </button>
        </form>
      ) : null}
      {tasks.isPending ? (
        <Loading />
      ) : tasks.isError ? (
        <ErrorState error={tasks.error} onRetry={() => void tasks.refetch()} />
      ) : items.length ? (
        <>
          <ul className="space-y-2">
            {items.map((t) => (
              <TaskRow key={t.id} t={t} onOpen={() => setEditing(t)} />
            ))}
          </ul>
          <LoadMore hasMore={Boolean(tasks.hasNextPage)} loading={tasks.isFetchingNextPage} onClick={() => void tasks.fetchNextPage()} />
        </>
      ) : (
        <Empty title={query ? "Nenhuma tarefa encontrada" : "Nenhuma tarefa aqui"}>{view === "done" ? "Tarefas concluídas aparecem aqui." : "Adicione uma tarefa acima ou pela captura rápida."}</Empty>
      )}
      {editing ? <TaskEditor key={`${editing.id}-${editing.version}`} task={editing} lists={lists.data ?? []} onClose={() => setEditing(null)} /> : null}
      {manageLists ? <ListsManager lists={lists.data ?? []} onClose={() => setManageLists(false)} /> : null}
    </>
  );
}

export default function TasksPage() {
  return (
    <Suspense fallback={<Loading />}>
      <TasksInner />
    </Suspense>
  );
}
