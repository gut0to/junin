"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { type FormEvent, Suspense, useState } from "react";

import { useToast } from "@/components/toast";
import { ConfirmDialog, Dialog, Empty, ErrorState, Field, Loading, PageHeader, StatusBadge, Tabs } from "@/components/ui";
import { ApiError, api, errorMessage } from "@/lib/api";
import { useTz } from "@/lib/auth";
import { dueLabel } from "@/lib/time";
import type { Contact, ContactPage, NotePage, Project, TaskPage } from "@/lib/types";

const STATUS: Record<string, string> = { active: "Ativo", paused: "Pausado", done: "Concluído", archived: "Arquivado" };

function ProjectEditor({ project, onClose }: { project: Project | null; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [name, setName] = useState(project?.name ?? "");
  const [description, setDescription] = useState(project?.description ?? "");
  const [status, setStatus] = useState(project?.status ?? "active");
  const [tags, setTags] = useState(project?.tags.join(", ") ?? "");
  const [contactIds, setContactIds] = useState<string[]>(project?.contact_ids ?? []);
  const [error, setError] = useState<string | null>(null);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const contacts = useQuery({ queryKey: ["contacts", "all-for-projects"], queryFn: () => api.get<ContactPage>("/contacts", { limit: 200 }) });

  const save = useMutation({
    mutationFn: () => {
      if (!name.trim()) throw new Error("Informe o nome do projeto.");
      const payload = {
        name: name.trim(),
        description: description.trim() || null,
        status,
        tags: tags
          .split(",")
          .map((t) => t.trim())
          .filter(Boolean),
        contact_ids: contactIds,
      };
      return project ? api.patch(`/projects/${project.id}`, { version: project.version, ...payload }) : api.post("/projects", payload);
    },
    onSuccess: () => {
      toast("Projeto salvo.");
      void qc.invalidateQueries({ queryKey: ["projects"] });
      onClose();
    },
    onError: (err) => setError(err instanceof ApiError && err.status === 409 ? "O projeto foi alterado em outro lugar. Reabra para ver a versão atual." : errorMessage(err)),
  });
  const remove = useMutation({
    mutationFn: () => api.del(`/projects/${project?.id}`),
    onSuccess: () => {
      toast("Projeto excluído. Tarefas e notas vinculadas foram mantidas.");
      void qc.invalidateQueries({ queryKey: ["projects"] });
      onClose();
    },
    onError: (err) => toast(errorMessage(err), "error"),
  });

  const submit = (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    save.mutate();
  };
  const toggleContact = (c: Contact) => setContactIds((prev) => (prev.includes(c.id) ? prev.filter((x) => x !== c.id) : [...prev, c.id]));

  return (
    <Dialog open title={project ? "Editar projeto" : "Novo projeto"} onClose={onClose} wide>
      <form onSubmit={submit} noValidate>
        <Field label="Nome">{(id) => <input id={id} className="input" value={name} maxLength={200} onChange={(e) => setName(e.target.value)} />}</Field>
        <Field label="Descrição">{(id) => <textarea id={id} className="input min-h-20" value={description} onChange={(e) => setDescription(e.target.value)} />}</Field>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <Field label="Situação">
            {(id) => (
              <select id={id} className="input" value={status} onChange={(e) => setStatus(e.target.value)}>
                {Object.entries(STATUS).map(([v, l]) => (
                  <option key={v} value={v}>
                    {l}
                  </option>
                ))}
              </select>
            )}
          </Field>
          <Field label="Etiquetas" hint="Separe por vírgulas">
            {(id) => <input id={id} className="input" value={tags} onChange={(e) => setTags(e.target.value)} />}
          </Field>
        </div>
        <fieldset className="mb-3">
          <legend className="label">Contatos vinculados</legend>
          {contacts.isPending ? (
            <Loading />
          ) : contacts.data?.items.length ? (
            <div className="flex flex-wrap gap-2">
              {contacts.data.items.map((c) => (
                <label key={c.id} className={`chip min-h-9 cursor-pointer px-3 ${contactIds.includes(c.id) ? "border-[var(--color-brand)] bg-[var(--color-accent-soft)] text-[var(--color-brand)]" : ""}`}>
                  <input type="checkbox" className="sr-only" checked={contactIds.includes(c.id)} onChange={() => toggleContact(c)} />
                  {c.display_name}
                </label>
              ))}
            </div>
          ) : (
            <p className="muted text-sm">Nenhum contato cadastrado.</p>
          )}
        </fieldset>
        {error ? (
          <p role="alert" className="mb-3 text-sm font-medium text-[var(--color-urgent)]">
            {error}
          </p>
        ) : null}
        <div className="flex flex-wrap justify-between gap-2">
          {project ? (
            <button type="button" className="btn btn-ghost text-[var(--color-urgent)]" onClick={() => setConfirmDelete(true)}>
              Excluir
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
        title="Excluir projeto?"
        message="O projeto será excluído. Tarefas e notas continuam existindo, sem o vínculo."
        confirmLabel="Excluir"
        danger
        busy={remove.isPending}
        onConfirm={() => remove.mutate()}
        onClose={() => setConfirmDelete(false)}
      />
    </Dialog>
  );
}

function ProjectDetail({ project, onEdit, onClose }: { project: Project; onEdit: () => void; onClose: () => void }) {
  const tz = useTz();
  const tasks = useQuery({ queryKey: ["tasks", "project", project.id], queryFn: () => api.get<TaskPage>("/tasks", { view: "open", project_id: project.id, limit: 100 }) });
  const notes = useQuery({ queryKey: ["notes", "project", project.id], queryFn: () => api.get<NotePage>("/notes", { project_id: project.id, limit: 100 }) });
  return (
    <Dialog open title={project.name} onClose={onClose} wide>
      <div className="space-y-4 text-sm">
        <div className="flex flex-wrap gap-2">
          <StatusBadge status={project.status === "active" ? "ok" : "disabled"} label={STATUS[project.status] ?? project.status} />
          {project.tags.map((t) => (
            <span key={t} className="chip">
              #{t}
            </span>
          ))}
        </div>
        {project.description ? <p className="whitespace-pre-wrap">{project.description}</p> : null}
        <section>
          <h3 className="mb-1 font-semibold">Tarefas abertas</h3>
          {tasks.isPending ? (
            <Loading />
          ) : tasks.isError ? (
            <ErrorState error={tasks.error} onRetry={() => void tasks.refetch()} />
          ) : tasks.data.items.length ? (
            <ul className="space-y-1">
              {tasks.data.items.map((t) => (
                <li key={t.id}>
                  <Link className="hover:underline" href={`/tasks?open=${t.id}`}>
                    {t.title}
                  </Link>{" "}
                  <span className="muted text-xs">{dueLabel(t, tz)}</span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="muted">Nenhuma tarefa aberta neste projeto. Vincule pela edição da tarefa via assistente ou importação.</p>
          )}
        </section>
        <section>
          <h3 className="mb-1 font-semibold">Notas</h3>
          {notes.isPending ? (
            <Loading />
          ) : notes.isError ? (
            <ErrorState error={notes.error} onRetry={() => void notes.refetch()} />
          ) : notes.data.items.length ? (
            <ul className="space-y-1">
              {notes.data.items.map((n) => (
                <li key={n.id}>{n.title}</li>
              ))}
            </ul>
          ) : (
            <p className="muted">Nenhuma nota vinculada.</p>
          )}
        </section>
        <div className="flex justify-end">
          <button type="button" className="btn btn-primary" onClick={onEdit}>
            Editar projeto
          </button>
        </div>
      </div>
    </Dialog>
  );
}

function ProjectsInner() {
  const router = useRouter();
  const params = useSearchParams();
  const [status, setStatus] = useState<"active" | "paused" | "done" | "archived">("active");
  const [editing, setEditing] = useState<Project | null | "new">(null);
  const q = useQuery({ queryKey: ["projects", status], queryFn: () => api.get<Project[]>("/projects", { status }) });
  const openId = params.get("open");
  const all = useQuery({ queryKey: ["projects", "detail", openId], queryFn: () => api.get<Project>(`/projects/${openId}`), enabled: Boolean(openId) });
  const close = () => router.replace("/projects", { scroll: false });

  return (
    <>
      <PageHeader
        title="Projetos"
        actions={
          <button type="button" className="btn btn-primary" onClick={() => setEditing("new")}>
            <Plus aria-hidden className="h-4 w-4" /> Projeto
          </button>
        }
      />
      <Tabs
        label="Situação"
        value={status}
        onChange={setStatus}
        options={[
          { value: "active", label: "Ativos" },
          { value: "paused", label: "Pausados" },
          { value: "done", label: "Concluídos" },
          { value: "archived", label: "Arquivados" },
        ]}
      />
      {q.isPending ? (
        <Loading />
      ) : q.isError ? (
        <ErrorState error={q.error} onRetry={() => void q.refetch()} />
      ) : q.data.length ? (
        <ul className="grid grid-cols-1 gap-2 sm:grid-cols-2">
          {q.data.map((p) => (
            <li key={p.id}>
              <button type="button" className="card w-full p-3 text-left hover:border-[var(--color-accent)]" onClick={() => router.replace(`/projects?open=${p.id}`, { scroll: false })}>
                <p className="font-semibold">{p.name}</p>
                {p.description ? <p className="muted line-clamp-2 text-sm">{p.description}</p> : null}
                <p className="muted mt-1 text-xs">
                  {p.open_tasks ?? 0} tarefa(s) aberta(s) · {p.notes ?? 0} nota(s) · {p.contact_ids?.length ?? 0} contato(s)
                </p>
              </button>
            </li>
          ))}
        </ul>
      ) : (
        <Empty title="Nenhum projeto aqui">Projetos agrupam tarefas, notas e contatos de um mesmo assunto.</Empty>
      )}
      {openId && all.data ? (
        <ProjectDetail
          project={all.data}
          onClose={close}
          onEdit={() => {
            setEditing(all.data);
            close();
          }}
        />
      ) : null}
      {openId && all.isError ? (
        <Dialog open title="Projeto" onClose={close}>
          <ErrorState error={all.error} />
        </Dialog>
      ) : null}
      {editing ? <ProjectEditor project={editing === "new" ? null : editing} onClose={() => setEditing(null)} /> : null}
    </>
  );
}

export default function ProjectsPage() {
  return (
    <Suspense fallback={<Loading />}>
      <ProjectsInner />
    </Suspense>
  );
}
