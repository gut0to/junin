"use client";

import { useInfiniteQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useEffect, useState } from "react";

import { useToast } from "@/components/toast";
import { Dialog, Empty, ErrorState, Field, LoadMore, Loading, PageHeader, StatusBadge, Tabs } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import { contactState } from "@/lib/contacts";
import type { Contact, ContactPage } from "@/lib/types";

function NewContact({ onClose }: { onClose: () => void }) {
  const router = useRouter();
  const qc = useQueryClient();
  const toast = useToast();
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [professional, setProfessional] = useState(true);
  const [notes, setNotes] = useState("");
  const [error, setError] = useState<string | null>(null);
  const create = useMutation({
    mutationFn: () => {
      if (!name.trim()) throw new Error("Informe o nome.");
      return api.post<Contact>("/contacts", { display_name: name.trim(), phone: phone.trim() || null, professional, notes: notes.trim() || null });
    },
    onSuccess: (c) => {
      toast("Contato criado. Ele só será monitorado se você autorizar.");
      void qc.invalidateQueries({ queryKey: ["contacts"] });
      onClose();
      router.push(`/contacts/${c.id}`);
    },
    onError: (err) => setError(errorMessage(err)),
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    create.mutate();
  };
  return (
    <Dialog open title="Novo contato" onClose={onClose}>
      <form onSubmit={submit} noValidate>
        <Field label="Nome">{(id) => <input id={id} className="input" value={name} maxLength={120} onChange={(e) => setName(e.target.value)} />}</Field>
        <Field label="Telefone (WhatsApp)" hint="Com DDI e DDD, ex.: +55 11 90000-0000. Guardado cifrado; usado só para casar mensagens.">
          {(id) => <input id={id} type="tel" className="input" value={phone} maxLength={40} onChange={(e) => setPhone(e.target.value)} />}
        </Field>
        <label className="mb-3 flex min-h-11 items-center gap-3 text-sm font-medium">
          <input type="checkbox" className="h-5 w-5" checked={professional} onChange={(e) => setProfessional(e.target.checked)} /> Contato profissional (somente estes podem ser monitorados)
        </label>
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
          <button type="submit" className="btn btn-primary" disabled={create.isPending}>
            Criar
          </button>
        </div>
      </form>
    </Dialog>
  );
}

export default function ContactsPage() {
  const [filter, setFilter] = useState<"all" | "allowed" | "not">("all");
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const [creating, setCreating] = useState(false);
  useEffect(() => {
    const id = window.setTimeout(() => setQuery(q.trim()), 300);
    return () => window.clearTimeout(id);
  }, [q]);
  const contacts = useInfiniteQuery({
    queryKey: ["contacts", filter, query],
    queryFn: ({ pageParam }) =>
      api.get<ContactPage>("/contacts", { q: query || undefined, allowed: filter === "all" ? undefined : filter === "allowed", cursor: pageParam, limit: 50 }),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (last) => last.next_cursor ?? undefined,
  });
  const items = contacts.data?.pages.flatMap((p) => p.items) ?? [];
  return (
    <>
      <PageHeader
        title="Contatos"
        subtitle="Somente contatos autorizados por você têm conversas analisadas."
        actions={
          <button type="button" className="btn btn-primary" onClick={() => setCreating(true)}>
            <Plus aria-hidden className="h-4 w-4" /> Contato
          </button>
        }
      />
      <Tabs
        label="Filtro de contatos"
        value={filter}
        onChange={setFilter}
        options={[
          { value: "all", label: "Todos" },
          { value: "allowed", label: "Autorizados" },
          { value: "not", label: "Não monitorados" },
        ]}
      />
      <label htmlFor="contact-search" className="sr-only">
        Buscar contatos
      </label>
      <input id="contact-search" type="search" className="input mb-3" placeholder="Buscar por nome" value={q} onChange={(e) => setQ(e.target.value)} />
      {contacts.isPending ? (
        <Loading />
      ) : contacts.isError ? (
        <ErrorState error={contacts.error} onRetry={() => void contacts.refetch()} />
      ) : items.length ? (
        <>
          <ul className="space-y-2">
            {items.map((c) => {
              const st = contactState(c);
              return (
                <li key={c.id}>
                  <Link href={`/contacts/${c.id}`} className="card flex items-center gap-3 p-3 hover:border-[var(--color-accent)]">
                    <span aria-hidden className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-[var(--color-accent-soft)] font-semibold text-[var(--color-brand)]">
                      {c.display_name.slice(0, 1).toUpperCase()}
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="block truncate font-medium">{c.display_name}</span>
                      <span className="muted block text-xs">
                        {c.open_obligations ? `${c.open_obligations} pendência(s) · ` : ""}
                        {c.ref_hint ?? (c.source === "manual" ? "Cadastrado manualmente" : c.source)}
                      </span>
                    </span>
                    <StatusBadge status={st.status} label={st.label} />
                  </Link>
                </li>
              );
            })}
          </ul>
          <LoadMore hasMore={Boolean(contacts.hasNextPage)} loading={contacts.isFetchingNextPage} onClick={() => void contacts.fetchNextPage()} />
        </>
      ) : (
        <Empty title="Nenhum contato">Cadastre um contato profissional e autorize o monitoramento, ou importe uma conversa exportada.</Empty>
      )}
      {creating ? <NewContact onClose={() => setCreating(false)} /> : null}
    </>
  );
}
