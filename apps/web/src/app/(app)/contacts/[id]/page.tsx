"use client";

import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Trash2 } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { type FormEvent, Suspense, useState } from "react";

import { MemoryStatus } from "@/components/memory-meta";
import { useReauth } from "@/components/reauth";
import { useToast } from "@/components/toast";
import { ConfirmDialog, Dialog, ErrorState, Field, LoadMore, Loading, PageHeader, StatusBadge, Tabs } from "@/components/ui";
import { ApiError, api, errorMessage } from "@/lib/api";
import { useTz } from "@/lib/auth";
import { contactState } from "@/lib/contacts";
import { ACTOR_LABEL, KIND_LABEL, OBLIGATION_STATUS } from "@/lib/labels";
import { dueLabel, formatDateTime } from "@/lib/time";
import type { Contact, ContextOut, Memory, MessagePage } from "@/lib/types";

type Tab = "context" | "messages" | "memory";

function EditContact({ c, onClose }: { c: Contact; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [name, setName] = useState(c.display_name);
  const [professional, setProfessional] = useState(c.professional);
  const [priority, setPriority] = useState(String(c.priority));
  const [notes, setNotes] = useState(c.notes ?? "");
  const [error, setError] = useState<string | null>(null);
  const save = useMutation({
    mutationFn: () => api.patch(`/contacts/${c.id}`, { version: c.version, display_name: name.trim(), professional, priority: Number(priority), notes: notes.trim() || null }),
    onSuccess: () => {
      toast("Contato atualizado.");
      void qc.invalidateQueries({ queryKey: ["contacts"] });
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
    <Dialog open title="Editar contato" onClose={onClose}>
      <form onSubmit={submit} noValidate>
        <Field label="Nome">{(id) => <input id={id} className="input" value={name} maxLength={120} onChange={(e) => setName(e.target.value)} />}</Field>
        <label className="mb-3 flex min-h-11 items-center gap-3 text-sm font-medium">
          <input type="checkbox" className="h-5 w-5" checked={professional} onChange={(e) => setProfessional(e.target.checked)} /> Contato profissional
        </label>
        <Field label="Importância" hint="Influencia a prioridade dos alertas deste contato.">
          {(id) => (
            <select id={id} className="input" value={priority} onChange={(e) => setPriority(e.target.value)}>
              {!["0", "5", "10"].includes(priority) ? <option value={priority}>Personalizada ({priority})</option> : null}
              <option value="0">Normal</option>
              <option value="5">Importante</option>
              <option value="10">Muito importante</option>
            </select>
          )}
        </Field>
        <Field label="Observações">{(id) => <textarea id={id} className="input min-h-16" value={notes} onChange={(e) => setNotes(e.target.value)} />}</Field>
        {error ? (
          <p role="alert" className="mb-3 text-sm font-medium text-[var(--color-urgent)]">
            {error}
          </p>
        ) : null}
        <div className="flex justify-end gap-2">
          <button type="button" className="btn btn-secondary" onClick={onClose}>
            Cancelar
          </button>
          <button type="submit" className="btn btn-primary" disabled={save.isPending || !name.trim()}>
            Salvar
          </button>
        </div>
      </form>
    </Dialog>
  );
}

function AllowDialog({ c, onClose }: { c: Contact; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [confirm, setConfirm] = useState(false);
  const [audio, setAudio] = useState(c.audio_opt_in);
  const allow = useMutation({
    mutationFn: () => api.post(`/contacts/${c.id}/allow`, { confirm, audio_opt_in: audio }),
    onSuccess: () => {
      toast("Contato autorizado.");
      void qc.invalidateQueries({ queryKey: ["contacts"] });
      onClose();
    },
    onError: (err) => toast(errorMessage(err), "error"),
  });
  return (
    <Dialog open title={`Autorizar ${c.display_name}`} onClose={onClose}>
      <ul className="mb-4 list-disc space-y-1 pl-5 text-sm">
        <li>Mensagens individuais com este contato passarão a ser analisadas para detectar cobranças, prazos e combinados.</li>
        <li>Grupos continuam ignorados. Nada é respondido ou enviado automaticamente.</li>
        <li>Você pode revogar a qualquer momento; a análise para imediatamente.</li>
      </ul>
      <label className="mb-2 flex min-h-11 items-start gap-3 text-sm">
        <input type="checkbox" className="mt-1 h-5 w-5" checked={confirm} onChange={(e) => setConfirm(e.target.checked)} />
        Confirmo que tenho base legítima para tratar estas conversas profissionais.
      </label>
      <label className="mb-4 flex min-h-11 items-start gap-3 text-sm">
        <input type="checkbox" className="mt-1 h-5 w-5" checked={audio} onChange={(e) => setAudio(e.target.checked)} />
        Também transcrever áudios deste contato (se a transcrição estiver ativa no servidor).
      </label>
      {!c.professional ? <p className="mb-3 text-sm text-[var(--color-warn)]">Marque o contato como profissional (Editar) antes de autorizar.</p> : null}
      <div className="flex justify-end gap-2">
        <button type="button" className="btn btn-secondary" onClick={onClose}>
          Cancelar
        </button>
        <button type="button" className="btn btn-primary" disabled={!confirm || allow.isPending || !c.professional} onClick={() => allow.mutate()}>
          Autorizar
        </button>
      </div>
    </Dialog>
  );
}

function Messages({ c }: { c: Contact }) {
  const tz = useTz();
  const q = useInfiniteQuery({
    queryKey: ["contacts", c.id, "messages"],
    queryFn: ({ pageParam }) => api.get<MessagePage>(`/contacts/${c.id}/messages`, { cursor: pageParam, limit: 50 }),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (last) => last.next_cursor ?? undefined,
    enabled: c.allowed,
  });
  if (!c.allowed) return <p className="muted text-sm">Conversas só ficam visíveis enquanto o contato está autorizado.</p>;
  if (q.isPending) return <Loading />;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => void q.refetch()} />;
  const items = q.data.pages.flatMap((p) => p.items);
  if (!items.length) return <p className="muted text-sm">Nenhuma mensagem recebida ou importada ainda.</p>;
  return (
    <>
      <p className="muted mb-2 text-xs">Conteúdo de terceiros: exibido como texto, nunca executado.</p>
      <ul className="space-y-2">
        {items.map((m) => (
          <li key={m.id} className={`max-w-[85%] rounded-xl p-2 text-sm ${m.direction === "outgoing" ? "ml-auto bg-[var(--color-accent-soft)] text-[var(--color-ink)]" : "card"}`}>
            <p className="whitespace-pre-wrap break-words">{m.body ?? (m.kind === "audio" ? `[áudio${m.transcription_status ? ` · transcrição: ${m.transcription_status}` : ""}]` : `[${m.kind}]`)}</p>
            <p className="muted mt-1 text-right text-[11px]">
              {formatDateTime(m.occurred_at, tz)} · {m.source === "authorized_import" ? "importada" : "WhatsApp"}
            </p>
          </li>
        ))}
      </ul>
      <LoadMore hasMore={Boolean(q.hasNextPage)} loading={q.isFetchingNextPage} onClick={() => void q.fetchNextPage()} />
    </>
  );
}

/** A short note title from the first sentence of the fact (the API requires one). */
function memoryTitle(text: string): string {
  const first = text.trim().split(/(?<=[.!?])\s/)[0] ?? text.trim();
  return first.length > 80 ? `${first.slice(0, 79).trimEnd()}…` : first.replace(/[.!?]+$/, "");
}

function MemoryTab({ c }: { c: Contact }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [fact, setFact] = useState("");
  const q = useQuery({ queryKey: ["memory", c.id], queryFn: () => api.get<Memory[]>("/memory", { contact_id: c.id }) });
  const invalidate = () => void qc.invalidateQueries({ queryKey: ["memory"] });
  const add = useMutation({
    mutationFn: () => api.post("/memory", { title: memoryTitle(fact), body: fact.trim(), kind: "fact", contact_id: c.id }),
    onSuccess: () => {
      setFact("");
      invalidate();
    },
    onError: (err) => toast(errorMessage(err), "error"),
  });
  const setStatus = useMutation({
    mutationFn: (m: { id: string; version: number; status: "confirmed" | "rejected" }) => api.patch(`/memory/${m.id}`, { version: m.version, status: m.status }),
    onSuccess: invalidate,
    onError: (err) => toast(errorMessage(err), "error"),
  });
  const remove = useMutation({
    mutationFn: (id: string) => api.del(`/memory/${id}`),
    onSuccess: invalidate,
    onError: (err) => toast(errorMessage(err), "error"),
  });
  return (
    <div>
      <p className="muted mb-2 text-sm">Fatos que ajudam o assistente a entender este contato. Fatos inferidos precisam da sua confirmação.</p>
      <form
        className="mb-3 flex gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          if (fact.trim()) add.mutate();
        }}
      >
        <label htmlFor="new-fact" className="sr-only">
          Novo fato
        </label>
        <input id="new-fact" className="input" placeholder="Ex.: prefere ser contatado de manhã" maxLength={500} value={fact} onChange={(e) => setFact(e.target.value)} />
        <button type="submit" className="btn btn-primary" disabled={!fact.trim() || add.isPending}>
          Adicionar
        </button>
      </form>
      {q.isPending ? (
        <Loading />
      ) : q.isError ? (
        <ErrorState error={q.error} onRetry={() => void q.refetch()} />
      ) : q.data.length ? (
        <ul className="space-y-2">
          {q.data.map((m) => (
            <li key={m.id} className="card flex flex-wrap items-center gap-2 p-2 text-sm">
              <Link href={`/memory/${m.id}`} className="min-w-0 flex-1 break-words hover:underline">
                {m.title === m.body ? m.body : <><span className="font-medium">{m.title}</span> <span className="muted">{m.body}</span></>}
              </Link>
              <MemoryStatus m={m} />
              {m.status === "inferred" ? (
                <>
                  <button type="button" className="btn btn-ghost" onClick={() => setStatus.mutate({ id: m.id, version: m.version, status: "confirmed" })}>
                    Confirmar
                  </button>
                  <button type="button" className="btn btn-ghost" onClick={() => setStatus.mutate({ id: m.id, version: m.version, status: "rejected" })}>
                    Rejeitar
                  </button>
                </>
              ) : null}
              <button type="button" className="btn btn-ghost" aria-label={`Excluir fato: ${m.title}`} onClick={() => remove.mutate(m.id)}>
                <Trash2 aria-hidden className="h-4 w-4" />
              </button>
            </li>
          ))}
        </ul>
      ) : (
        <p className="muted text-sm">Nenhum fato registrado.</p>
      )}
    </div>
  );
}

function ContextTab({ id }: { id: string }) {
  const tz = useTz();
  const q = useQuery({ queryKey: ["contacts", id, "context"], queryFn: () => api.get<ContextOut>(`/contacts/${id}/context`) });
  if (q.isPending) return <Loading />;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => void q.refetch()} />;
  const d = q.data;
  const str = (v: unknown) => (typeof v === "string" ? v : null);
  return (
    <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
      <section className="card p-3">
        <h3 className="mb-1 font-semibold">Pendências</h3>
        {d.obligations.length ? (
          <ul className="space-y-1 text-sm">
            {d.obligations.map((o) => (
              <li key={String(o.id)}>
                <span className="chip mr-1">{KIND_LABEL[String(o.kind)] ?? String(o.kind)}</span>
                {str(o.topic) ?? "Sem assunto"}
                <span className="muted text-xs">
                  {" "}
                  · {ACTOR_LABEL[String(o.actor)]} · {OBLIGATION_STATUS[String(o.status)] ?? String(o.status)}
                  {o.due_at || o.due_date ? ` · ${dueLabel({ due_at: str(o.due_at), due_date: str(o.due_date) }, tz)}` : ""}
                </span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="muted text-sm">Nenhuma pendência aberta.</p>
        )}
      </section>
      <section className="card p-3">
        <h3 className="mb-1 font-semibold">Tarefas</h3>
        {d.tasks.length ? (
          <ul className="space-y-1 text-sm">
            {d.tasks.map((t) => (
              <li key={String(t.id)}>
                <Link href={`/tasks?open=${String(t.id)}`} className="hover:underline">
                  {String(t.title)}
                </Link>
                <span className="muted text-xs"> {dueLabel({ due_at: str(t.due_at), due_date: str(t.due_date) }, tz)}</span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="muted text-sm">Nenhuma tarefa aberta.</p>
        )}
      </section>
      <section className="card p-3">
        <h3 className="mb-1 font-semibold">Notas</h3>
        {d.notes.length ? (
          <ul className="space-y-1 text-sm">
            {d.notes.map((n) => (
              <li key={String(n.id)}>{String(n.title)}</li>
            ))}
          </ul>
        ) : (
          <p className="muted text-sm">Nenhuma nota vinculada.</p>
        )}
      </section>
      <section className="card p-3">
        <h3 className="mb-1 font-semibold">Projetos</h3>
        {d.projects.length ? (
          <ul className="space-y-1 text-sm">
            {d.projects.map((p) => (
              <li key={String(p.id)}>
                <Link href={`/projects?open=${String(p.id)}`} className="hover:underline">
                  {String(p.name)}
                </Link>
              </li>
            ))}
          </ul>
        ) : (
          <p className="muted text-sm">Nenhum projeto vinculado.</p>
        )}
      </section>
    </div>
  );
}

function ContactDetail() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const params = useSearchParams();
  const qc = useQueryClient();
  const toast = useToast();
  const withReauth = useReauth();
  const [tab, setTab] = useState<Tab>(params.get("tab") === "messages" ? "messages" : "context");
  const [editing, setEditing] = useState(false);
  const [allowing, setAllowing] = useState(false);
  const [confirm, setConfirm] = useState<"revoke" | "block" | "delete" | null>(null);

  const q = useQuery({ queryKey: ["contacts", id], queryFn: () => api.get<Contact>(`/contacts/${id}`) });
  const act = useMutation({
    mutationFn: async (kind: "revoke" | "block" | "delete") => {
      if (kind === "delete") return withReauth(() => api.del(`/contacts/${id}`));
      return api.post(`/contacts/${id}/${kind}`);
    },
    onSuccess: (_r, kind) => {
      setConfirm(null);
      void qc.invalidateQueries({ queryKey: ["contacts"] });
      void qc.invalidateQueries({ queryKey: ["alerts"] });
      if (kind === "delete") {
        toast("Contato e dados derivados excluídos.");
        router.replace("/contacts");
      } else toast(kind === "revoke" ? "Monitoramento revogado." : "Contato bloqueado.");
    },
    onError: (err) => {
      setConfirm(null);
      if (!(err instanceof ApiError && err.code === "reauth_cancelled")) toast(errorMessage(err), "error");
    },
  });

  if (q.isPending) return <Loading />;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => void q.refetch()} />;
  const c = q.data;
  const st = contactState(c);

  return (
    <>
      <Link href="/contacts" className="btn btn-ghost mb-2 -ml-2">
        <ArrowLeft aria-hidden className="h-4 w-4" /> Contatos
      </Link>
      <PageHeader
        title={c.display_name}
        subtitle={
          <span className="flex flex-wrap items-center gap-2">
            <StatusBadge status={st.status} label={st.label} />
            {c.ref_hint ? <span>{c.ref_hint}</span> : null}
            {c.last_message_at ? <span>Última mensagem {formatDateTime(c.last_message_at, c.timezone ?? "America/Sao_Paulo")}</span> : null}
          </span>
        }
        actions={
          <>
            <button type="button" className="btn btn-secondary" onClick={() => setEditing(true)}>
              Editar
            </button>
            {c.allowed ? (
              <button type="button" className="btn btn-secondary" onClick={() => setConfirm("revoke")}>
                Revogar
              </button>
            ) : (
              <button type="button" className="btn btn-primary" onClick={() => setAllowing(true)}>
                Autorizar
              </button>
            )}
            {!c.blocked_at ? (
              <button type="button" className="btn btn-ghost" onClick={() => setConfirm("block")}>
                Bloquear
              </button>
            ) : null}
            <button type="button" className="btn btn-ghost text-[var(--color-urgent)]" onClick={() => setConfirm("delete")}>
              Excluir
            </button>
          </>
        }
      />
      {c.notes ? <p className="card mb-3 whitespace-pre-wrap p-3 text-sm">{c.notes}</p> : null}
      <Tabs
        label="Seções do contato"
        value={tab}
        onChange={setTab}
        options={[
          { value: "context", label: "Contexto" },
          { value: "messages", label: "Conversa" },
          { value: "memory", label: "Memória" },
        ]}
      />
      {tab === "context" ? <ContextTab id={c.id} /> : tab === "messages" ? <Messages c={c} /> : <MemoryTab c={c} />}

      {editing ? <EditContact c={c} onClose={() => setEditing(false)} /> : null}
      {allowing ? <AllowDialog c={c} onClose={() => setAllowing(false)} /> : null}
      <ConfirmDialog
        open={confirm !== null}
        title={confirm === "delete" ? "Excluir contato e dados?" : confirm === "block" ? "Bloquear contato?" : "Revogar monitoramento?"}
        message={
          confirm === "delete"
            ? "Apaga o contato, mensagens, mídias, alertas e pendências derivadas. Um registro técnico (sem conteúdo) garante que um backup restaurado não traga os dados de volta. Não dá para desfazer."
            : confirm === "block"
              ? "Nenhuma mensagem deste contato será coletada ou analisada. O histórico continua até você excluir."
              : "Novas mensagens deixam de ser coletadas e analisadas. O histórico fica guardado até você excluir."
        }
        confirmLabel={confirm === "delete" ? "Excluir tudo" : confirm === "block" ? "Bloquear" : "Revogar"}
        danger={confirm !== "revoke"}
        busy={act.isPending}
        onConfirm={() => confirm && act.mutate(confirm)}
        onClose={() => setConfirm(null)}
      />
    </>
  );
}

export default function ContactDetailPage() {
  return (
    <Suspense fallback={<Loading />}>
      <ContactDetail />
    </Suspense>
  );
}
