"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, Send, Trash2 } from "lucide-react";
import Link from "next/link";
import { type FormEvent, useEffect, useRef, useState } from "react";

import { useToast } from "@/components/toast";
import { ConfirmDialog, ErrorState, Loading, PageHeader, StatusBadge } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import { useTz } from "@/lib/auth";
import { formatDateTime } from "@/lib/time";
import type { ChatAction, ChatOut } from "@/lib/types";

interface SessionItem {
  id: string;
  title: string | null;
  updated_at: string;
}

const REF_LABEL: Record<string, string> = { task: "Tarefa", note: "Nota", alert: "Alerta", event: "Evento", contact: "Contato", obligation: "Pendência", message: "Mensagem", reminder: "Lembrete" };

function refLink(ref: unknown): { href: string | null; label: string } | null {
  if (!ref || typeof ref !== "object") return null;
  const r = ref as { type?: string; id?: string; link?: string; contact_id?: string };
  if (!r.type || !r.id) return null;
  const label = REF_LABEL[r.type] ?? r.type;
  if (r.link && r.link.startsWith("/") && !r.link.startsWith("//")) return { href: r.link, label };
  const map: Record<string, string> = {
    task: `/tasks?open=${r.id}`,
    note: `/notes?open=${r.id}`,
    alert: `/inbox?open=${r.id}`,
    event: `/calendar?event=${r.id}`,
    contact: `/contacts/${r.id}`,
    obligation: "/inbox?view=obligations",
    reminder: "/calendar",
  };
  return { href: map[r.type] ?? null, label };
}

const EXAMPLES = ["resumo do meu dia", "alertas", "tarefa: enviar proposta amanhã", "lembrete: ligar para o fornecedor amanhã às 9h", "nota: Ideias — revisar orçamento", "buscar orçamento"];

export default function AssistantPage() {
  const tz = useTz();
  const toast = useToast();
  const qc = useQueryClient();
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [chat, setChat] = useState<ChatOut | null>(null);
  const [text, setText] = useState("");
  const [deleting, setDeleting] = useState<string | null>(null);
  const endRef = useRef<HTMLDivElement>(null);

  const sessions = useQuery({ queryKey: ["chat", "sessions"], queryFn: () => api.get<SessionItem[]>("/chat/sessions") });
  const load = useQuery({ queryKey: ["chat", "session", sessionId], queryFn: () => api.get<ChatOut>(`/chat/sessions/${sessionId}`), enabled: Boolean(sessionId) && chat?.session_id !== sessionId });

  const view: ChatOut | null = sessionId ? (chat?.session_id === sessionId ? chat : (load.data ?? null)) : chat;
  useEffect(() => {
    endRef.current?.scrollIntoView({ block: "end" });
  }, [view?.messages.length]);

  const send = useMutation({
    mutationFn: (content: string) => api.post<ChatOut>("/chat/messages", { session_id: sessionId, content }),
    onSuccess: (r) => {
      setChat(r);
      setSessionId(r.session_id);
      setText("");
      void qc.invalidateQueries({ queryKey: ["chat", "sessions"] });
    },
    onError: (err) => toast(errorMessage(err), "error"),
  });
  const decide = useMutation({
    mutationFn: ({ a, ok }: { a: ChatAction; ok: boolean }) => api.post<ChatAction>(`/chat/actions/${a.id}/${ok ? "confirm" : "cancel"}`),
    onSuccess: (updated, v) => {
      if (view) setChat({ ...view, actions: view.actions.map((x) => (x.id === updated.id ? updated : x)) });
      toast(v.ok ? (updated.status === "executed" ? "Feito." : "Não foi possível executar.") : "Ação cancelada.", updated.status === "failed" ? "error" : "ok");
      void qc.invalidateQueries({ queryKey: ["tasks"] });
      void qc.invalidateQueries({ queryKey: ["notes"] });
      void qc.invalidateQueries({ queryKey: ["reminders"] });
      void qc.invalidateQueries({ queryKey: ["dashboard"] });
    },
    onError: (err) => toast(errorMessage(err), "error"),
  });
  const remove = useMutation({
    mutationFn: (id: string) => api.del(`/chat/sessions/${id}`),
    onSuccess: (_r, id) => {
      setDeleting(null);
      if (id === sessionId) {
        setSessionId(null);
        setChat(null);
      }
      void qc.invalidateQueries({ queryKey: ["chat", "sessions"] });
    },
    onError: (err) => toast(errorMessage(err), "error"),
  });

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const content = text.trim();
    if (content) send.mutate(content);
  };

  return (
    <>
      <PageHeader
        title="Assistente"
        subtitle={
          <span className="flex flex-wrap items-center gap-2">
            Consulta seus dados e propõe ações; nada é criado sem sua confirmação. Só anotações de memória são gravadas direto, como hipótese para você revisar. {view ? <StatusBadge status={view.engine} /> : null}
          </span>
        }
        actions={
          <button
            type="button"
            className="btn btn-secondary"
            onClick={() => {
              setSessionId(null);
              setChat(null);
            }}
          >
            <Plus aria-hidden className="h-4 w-4" /> Nova conversa
          </button>
        }
      />
      <div className="grid grid-cols-1 gap-4 md:grid-cols-[minmax(0,1fr)_14rem]">
        <section aria-label="Conversa" className="card flex min-h-[50vh] flex-col p-3">
          <div className="flex-1 space-y-3 overflow-y-auto" aria-live="polite">
            {load.isFetching && !view ? <Loading /> : null}
            {load.isError ? <ErrorState error={load.error} onRetry={() => void load.refetch()} /> : null}
            {!view && !load.isFetching ? (
              <div className="muted text-sm">
                <p className="mb-2">Experimente:</p>
                <div className="flex flex-wrap gap-2">
                  {EXAMPLES.map((ex) => (
                    <button key={ex} type="button" className="chip min-h-9 px-3" onClick={() => send.mutate(ex)} disabled={send.isPending}>
                      {ex}
                    </button>
                  ))}
                </div>
              </div>
            ) : null}
            {view?.messages.map((m) => (
              <div key={m.id} className={`max-w-[90%] rounded-xl p-3 text-sm ${m.role === "user" ? "ml-auto bg-[var(--color-brand)] text-white" : "border border-[var(--border)]"}`}>
                <p className="whitespace-pre-wrap break-words">{m.content}</p>
                {m.refs.length ? (
                  <div className="mt-2 flex flex-wrap gap-1">
                    {m.refs.map((r, i) => {
                      const l = refLink(r);
                      if (!l) return null;
                      return l.href ? (
                        <Link key={i} href={l.href} className="chip hover:border-[var(--color-accent)]">
                          {l.label}
                        </Link>
                      ) : (
                        <span key={i} className="chip">
                          {l.label}
                        </span>
                      );
                    })}
                  </div>
                ) : null}
                <p className={`mt-1 text-[11px] ${m.role === "user" ? "text-white/70" : "muted"}`}>{formatDateTime(m.created_at, tz)}</p>
              </div>
            ))}
            {view?.actions.length ? (
              <div className="space-y-2">
                {view.actions.map((a) => (
                  <div key={a.id} className="rounded-xl border border-[var(--color-accent)] p-3 text-sm">
                    <p className="font-medium">{a.description}</p>
                    {a.status === "pending" ? (
                      <div className="mt-2 flex gap-2">
                        <button type="button" className="btn btn-primary" disabled={decide.isPending} onClick={() => decide.mutate({ a, ok: true })}>
                          Confirmar
                        </button>
                        <button type="button" className="btn btn-secondary" disabled={decide.isPending} onClick={() => decide.mutate({ a, ok: false })}>
                          Cancelar
                        </button>
                      </div>
                    ) : (
                      <p className="muted mt-1">{a.status === "executed" ? "Executada." : a.status === "cancelled" ? "Cancelada." : a.status === "failed" ? "Falhou." : a.status}</p>
                    )}
                  </div>
                ))}
              </div>
            ) : null}
            <div ref={endRef} />
          </div>
          <form onSubmit={submit} className="mt-3 flex gap-2 border-t border-[var(--border)] pt-3">
            <label htmlFor="chat-input" className="sr-only">
              Mensagem para o assistente
            </label>
            <input id="chat-input" className="input" placeholder="Pergunte ou peça algo" value={text} maxLength={4000} onChange={(e) => setText(e.target.value)} />
            <button type="submit" className="btn btn-primary" disabled={!text.trim() || send.isPending} aria-label="Enviar">
              <Send aria-hidden className="h-5 w-5" />
            </button>
          </form>
        </section>
        <aside aria-label="Histórico de conversas">
          <h2 className="mb-2 text-sm font-semibold">Histórico</h2>
          {sessions.isPending ? (
            <Loading />
          ) : sessions.isError ? (
            <ErrorState error={sessions.error} onRetry={() => void sessions.refetch()} />
          ) : sessions.data.length ? (
            <ul className="space-y-1">
              {sessions.data.map((s) => (
                <li key={s.id} className={`flex items-center gap-1 rounded-lg ${s.id === sessionId ? "bg-[var(--color-accent-soft)] text-[var(--color-brand)]" : ""}`}>
                  <button type="button" className="min-h-11 min-w-0 flex-1 truncate px-2 text-left text-sm" onClick={() => setSessionId(s.id)}>
                    {s.title || "Conversa"}
                    <span className="muted block text-[11px]">{formatDateTime(s.updated_at, tz)}</span>
                  </button>
                  <button type="button" className="btn btn-ghost" aria-label={`Excluir conversa ${s.title ?? ""}`} onClick={() => setDeleting(s.id)}>
                    <Trash2 aria-hidden className="h-4 w-4" />
                  </button>
                </li>
              ))}
            </ul>
          ) : (
            <p className="muted text-sm">Nenhuma conversa ainda.</p>
          )}
        </aside>
      </div>
      <ConfirmDialog
        open={Boolean(deleting)}
        title="Excluir conversa?"
        message="O histórico desta conversa com o assistente será apagado."
        confirmLabel="Excluir"
        danger
        busy={remove.isPending}
        onConfirm={() => deleting && remove.mutate(deleting)}
        onClose={() => setDeleting(null)}
      />
    </>
  );
}
