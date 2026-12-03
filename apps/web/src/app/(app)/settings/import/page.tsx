"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Upload } from "lucide-react";
import Link from "next/link";
import { type FormEvent, useState } from "react";

import { useToast } from "@/components/toast";
import { ConfirmDialog, ErrorState, Field, Loading, PageHeader, StatusBadge } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import { useTz } from "@/lib/auth";
import { formatDateTime } from "@/lib/time";
import type { ContactPage, ImportBatch, ImportPreview } from "@/lib/types";

const MAX_BYTES = 10 * 1024 * 1024;

const FIELD_LABEL: Record<string, string> = {
  title: "Título *",
  type: "Tipo (tarefa/nota/evento/lembrete)",
  list: "Lista",
  body: "Descrição / texto",
  due_date: "Prazo (data)",
  due_at: "Prazo (data e hora)",
  priority: "Prioridade",
  status: "Situação",
  recurrence: "Recorrência",
  remind_at: "Lembrete em",
  tags: "Etiquetas",
  start_at: "Início (data e hora)",
  end_at: "Fim (data e hora)",
  start_date: "Início (data)",
  end_date: "Fim (data)",
  location: "Local",
  external_id: "ID de origem",
};

const ERROR_LABEL: Record<string, string> = {
  local_date_needs_confirmation: "Data no formato local (dd/mm/aaaa): marque a confirmação e gere a prévia de novo",
  datetime_without_offset: "Data e hora sem fuso: marque a confirmação de datas locais",
  invalid_date: "Data inválida",
  invalid_datetime: "Data e hora inválidas",
  missing_title: "Sem título",
  title_too_long: "Título longo demais (máx. 300)",
  unknown_type: "Tipo desconhecido (use tarefa, nota, evento ou lembrete)",
  invalid_priority: "Prioridade inválida",
  invalid_status: "Situação inválida",
  invalid_recurrence: "Recorrência inválida",
  recurrence_without_due: "Recorrência sem data",
  missing_remind_at: "Lembrete sem data/hora",
  missing_event_time: "Evento sem início",
  end_before_start: "Fim antes do início",
};

const STATUS_LABEL: Record<string, string> = {
  previewed: "Prévia",
  committed: "Importado",
  partial: "Importado parcialmente",
  failed: "Falhou",
  rolled_back: "Desfeito",
  rollback_partial: "Desfeito em parte",
  discarded: "Descartado",
};

function History() {
  const tz = useTz();
  const qc = useQueryClient();
  const toast = useToast();
  const [rollingBack, setRollingBack] = useState<ImportBatch | null>(null);
  const q = useQuery({ queryKey: ["imports"], queryFn: () => api.get<ImportBatch[]>("/imports") });
  const rollback = useMutation({
    mutationFn: (id: string) => api.post<ImportBatch>(`/imports/${id}/rollback`),
    onSuccess: (b) => {
      setRollingBack(null);
      const c = b.counts as { rolled_back?: number; conflicts?: number };
      toast(`Desfeito: ${c.rolled_back ?? 0} item(ns) removido(s)${c.conflicts ? `; ${c.conflicts} mantido(s) porque foram editados depois` : ""}.`);
      void qc.invalidateQueries();
    },
    onError: (err) => toast(errorMessage(err), "error"),
  });
  const discard = useMutation({
    mutationFn: (id: string) => api.del(`/imports/${id}`),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["imports"] }),
    onError: (err) => toast(errorMessage(err), "error"),
  });
  if (q.isPending) return <Loading />;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => void q.refetch()} />;
  if (!q.data.length) return <p className="muted text-sm">Nenhuma importação ainda.</p>;
  return (
    <>
      <ul className="divide-y divide-[var(--border)] text-sm">
        {q.data.map((b) => (
          <li key={b.id} className="flex flex-wrap items-center gap-2 py-2">
            <span className="min-w-0 flex-1">
              {b.filename || b.source} <StatusBadge status={b.status === "committed" ? "ok" : b.status === "failed" ? "error" : "pending"} label={STATUS_LABEL[b.status] ?? b.status} />
              <span className="muted block text-xs">
                {formatDateTime(b.created_at, tz)} ·{" "}
                {Object.entries(b.counts)
                  .map(([k, v]) => `${k}: ${String(v)}`)
                  .join(" · ")}
              </span>
            </span>
            {b.status === "committed" || b.status === "partial" ? (
              <button type="button" className="btn btn-ghost" onClick={() => setRollingBack(b)}>
                Desfazer
              </button>
            ) : null}
            {b.status === "previewed" ? (
              <button type="button" className="btn btn-ghost" onClick={() => discard.mutate(b.id)}>
                Descartar prévia
              </button>
            ) : null}
          </li>
        ))}
      </ul>
      <ConfirmDialog
        open={Boolean(rollingBack)}
        title="Desfazer importação?"
        message="Remove os itens criados por esta importação que não foram editados desde então. Itens editados são mantidos e listados como conflito."
        confirmLabel="Desfazer"
        danger
        busy={rollback.isPending}
        onConfirm={() => rollingBack && rollback.mutate(rollingBack.id)}
        onClose={() => setRollingBack(null)}
      />
    </>
  );
}

export default function ImportPage() {
  const tz = useTz();
  const qc = useQueryClient();
  const toast = useToast();
  const [file, setFile] = useState<File | null>(null);
  const [whatsapp, setWhatsapp] = useState(false);
  const [contactId, setContactId] = useState("");
  const [ownerName, setOwnerName] = useState("");
  const [dateOrder, setDateOrder] = useState<"" | "dmy" | "mdy">("");
  const [acceptLocal, setAcceptLocal] = useState(false);
  const [mapping, setMapping] = useState<Record<string, string> | null>(null);
  const [preview, setPreview] = useState<ImportPreview | null>(null);
  const [mode, setMode] = useState<"all_or_nothing" | "partial">("all_or_nothing");
  const [importDuplicates, setImportDuplicates] = useState(false);
  const [confirmDates, setConfirmDates] = useState(false);
  const [analyzeAll, setAnalyzeAll] = useState(false);
  const [result, setResult] = useState<ImportBatch | null>(null);
  const [error, setError] = useState<string | null>(null);

  const contacts = useQuery({ queryKey: ["contacts", "allowed-for-import"], queryFn: () => api.get<ContactPage>("/contacts", { allowed: true, limit: 200 }), enabled: whatsapp });

  const doPreview = useMutation({
    mutationFn: (withMapping: boolean) => {
      if (!file) throw new Error("Escolha um arquivo.");
      if (file.size > MAX_BYTES) throw new Error("Arquivo maior que 10 MB.");
      const form = new FormData();
      form.append("file", file);
      form.append("accept_local_dates", String(acceptLocal));
      form.append("timezone", tz);
      if (whatsapp) {
        if (!contactId || !ownerName.trim()) throw new Error("Escolha o contato e informe seu nome como aparece na conversa.");
        form.append("contact_id", contactId);
        form.append("owner_name", ownerName.trim());
        if (dateOrder) form.append("date_order", dateOrder);
      }
      if (withMapping && mapping) form.append("mapping", JSON.stringify(mapping));
      return api.upload<ImportPreview>("/imports/preview", form);
    },
    onSuccess: (p) => {
      setPreview(p);
      setMapping((p.mapping as Record<string, string> | undefined) ?? {});
      setResult(null);
      setConfirmDates(false);
      void qc.invalidateQueries({ queryKey: ["imports"] });
    },
    onError: (err) => setError(errorMessage(err)),
  });

  const commit = useMutation({
    mutationFn: () => api.post<ImportBatch>(`/imports/${preview?.batch_id}/commit`, { mode, import_duplicates: importDuplicates, confirm_dates: confirmDates, analyze_all: analyzeAll }),
    onSuccess: (b) => {
      setResult(b);
      setPreview(null);
      toast("Importação concluída.");
      void qc.invalidateQueries();
    },
    onError: (err) => setError(errorMessage(err)),
  });

  const submit = (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    doPreview.mutate(false);
  };

  const counts = (preview?.counts ?? {}) as Record<string, number>;
  const isWa = preview?.kind === "whatsapp_txt";

  return (
    <>
      <Link href="/settings?tab=integrations" className="btn btn-ghost mb-2 -ml-2">
        <ArrowLeft aria-hidden className="h-4 w-4" /> Ajustes
      </Link>
      <PageHeader title="Importar dados" subtitle="Nada é gravado antes da sua confirmação. O arquivo é processado e descartado; você pode desfazer depois." />

      <form onSubmit={submit} className="card mb-4 p-4" noValidate>
        <fieldset className="mb-3">
          <legend className="label">O que você vai importar?</legend>
          <label className="flex min-h-11 items-center gap-3 text-sm">
            <input type="radio" name="kind" className="h-5 w-5" checked={!whatsapp} onChange={() => setWhatsapp(false)} /> Tarefas, notas, eventos ou lembretes (CSV, JSON ou TXT)
          </label>
          <label className="flex min-h-11 items-center gap-3 text-sm">
            <input type="radio" name="kind" className="h-5 w-5" checked={whatsapp} onChange={() => setWhatsapp(true)} /> Conversa exportada do WhatsApp (.txt) de um contato autorizado
          </label>
        </fieldset>
        <Field label="Arquivo" hint="Até 10 MB e 10 mil linhas. CSV com vírgula ou ponto e vírgula, UTF-8.">
          {(id) => (
            <input
              id={id}
              type="file"
              accept=".csv,.json,.txt,text/csv,application/json,text/plain"
              className="input"
              onChange={(e) => {
                setFile(e.target.files?.[0] ?? null);
                setPreview(null);
                setMapping(null);
                setResult(null);
              }}
            />
          )}
        </Field>
        {whatsapp ? (
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <Field label="Contato da conversa" hint="Somente contatos autorizados.">
              {(id) => (
                <select id={id} className="input" value={contactId} onChange={(e) => setContactId(e.target.value)}>
                  <option value="">Escolha…</option>
                  {contacts.data?.items.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.display_name}
                    </option>
                  ))}
                </select>
              )}
            </Field>
            <Field label="Seu nome como aparece no arquivo">{(id) => <input id={id} className="input" value={ownerName} maxLength={80} onChange={(e) => setOwnerName(e.target.value)} />}</Field>
            <Field label="Formato das datas">
              {(id) => (
                <select id={id} className="input" value={dateOrder} onChange={(e) => setDateOrder(e.target.value as typeof dateOrder)}>
                  <option value="">Detectar</option>
                  <option value="dmy">Dia/mês (Brasil)</option>
                  <option value="mdy">Mês/dia</option>
                </select>
              )}
            </Field>
          </div>
        ) : (
          <label className="mb-3 flex min-h-11 items-start gap-3 text-sm">
            <input type="checkbox" className="mt-1 h-5 w-5" checked={acceptLocal} onChange={(e) => setAcceptLocal(e.target.checked)} />
            Datas como 25/12/2026 ou 25/12/2026 14:30 estão no padrão brasileiro (dia/mês) e no meu fuso ({tz}).
          </label>
        )}
        {!whatsapp ? (
          <p className="muted mb-3 text-xs">
            Formato sugerido: colunas <code className="break-all">type,title,list,body,due_date,due_at,priority,status,recurrence,remind_at,tags</code>. Não há exportação oficial confirmada do Mindlist; use o que o app permitir
            exportar ou monte o CSV.
          </p>
        ) : null}
        {error ? (
          <p role="alert" className="mb-3 text-sm font-medium text-[var(--color-urgent)]">
            {error}
          </p>
        ) : null}
        <button type="submit" className="btn btn-primary" disabled={!file || doPreview.isPending}>
          <Upload aria-hidden className="h-4 w-4" /> {doPreview.isPending ? "Lendo…" : "Gerar prévia"}
        </button>
      </form>

      {preview ? (
        <section className="card mb-4 p-4" aria-label="Prévia da importação">
          <h2 className="mb-2 font-semibold">Prévia</h2>
          <p className="mb-2 text-sm">
            Tipo detectado: <strong>{preview.kind}</strong>
            {preview.delimiter ? ` · separador “${preview.delimiter}”` : ""} · {counts.total ?? 0} linha(s): {counts.valid ?? 0} válida(s), {counts.duplicate ?? 0} duplicada(s), {counts.error ?? 0} com erro.
          </p>
          {preview.warnings.length ? (
            <ul className="mb-3 space-y-1 rounded-lg bg-[var(--color-warn-soft)] p-3 text-sm text-[var(--color-warn)]">
              {preview.warnings.map((w) => (
                <li key={w}>{w}</li>
              ))}
            </ul>
          ) : null}

          {!isWa && preview.columns?.length ? (
            <details className="mb-3" open={!mapping?.title}>
              <summary className="cursor-pointer text-sm font-medium">Mapeamento de colunas</summary>
              <div className="mt-2 grid grid-cols-1 gap-2 sm:grid-cols-2">
                {Object.keys(FIELD_LABEL).map((f) => (
                  <Field key={f} label={FIELD_LABEL[f] ?? f}>
                    {(id) => (
                      <select id={id} className="input" value={mapping?.[f] ?? ""} onChange={(e) => setMapping({ ...(mapping ?? {}), [f]: e.target.value })}>
                        <option value="">— não importar —</option>
                        {preview.columns?.map((c) => (
                          <option key={c} value={c}>
                            {c}
                          </option>
                        ))}
                      </select>
                    )}
                  </Field>
                ))}
              </div>
              <button type="button" className="btn btn-secondary" disabled={doPreview.isPending} onClick={() => doPreview.mutate(true)}>
                Aplicar mapeamento e gerar nova prévia
              </button>
            </details>
          ) : null}

          {preview.sample.length ? (
            <div className="mb-3 overflow-x-auto">
              <table className="w-full text-left text-xs">
                <caption className="sr-only">Amostra das primeiras linhas</caption>
                <thead>
                  <tr className="border-b border-[var(--border)]">
                    {Object.keys(preview.sample[0] ?? {}).map((k) => (
                      <th key={k} scope="col" className="p-1 font-semibold">
                        {k}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {preview.sample.map((row, i) => (
                    <tr key={i} className="border-b border-[var(--border)] align-top">
                      {Object.keys(preview.sample[0] ?? {}).map((k) => (
                        <td key={k} className="max-w-48 truncate p-1">
                          {Array.isArray(row[k]) ? (row[k] as unknown[]).join(", ") : String(row[k] ?? "")}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : null}

          {preview.errors.length ? (
            <details className="mb-3">
              <summary className="cursor-pointer text-sm font-medium text-[var(--color-urgent)]">{preview.errors.length} linha(s) com erro</summary>
              <ul className="mt-1 max-h-48 overflow-y-auto text-xs">
                {preview.errors.map((e, i) => (
                  <li key={i}>
                    Linha {String(e.row)}: {ERROR_LABEL[String(e.code)] ?? String(e.code)}
                  </li>
                ))}
              </ul>
            </details>
          ) : null}

          <fieldset className="mb-3 space-y-1 text-sm">
            <legend className="label">Ao confirmar</legend>
            {!isWa ? (
              <>
                <label className="flex min-h-11 items-center gap-3">
                  <input type="radio" name="mode" className="h-5 w-5" checked={mode === "all_or_nothing"} onChange={() => setMode("all_or_nothing")} /> Importar só se não houver erros
                </label>
                <label className="flex min-h-11 items-center gap-3">
                  <input type="radio" name="mode" className="h-5 w-5" checked={mode === "partial"} onChange={() => setMode("partial")} /> Importar as linhas válidas e ignorar as com erro
                </label>
              </>
            ) : null}
            {counts.duplicate ? (
              <label className="flex min-h-11 items-center gap-3">
                <input type="checkbox" className="h-5 w-5" checked={importDuplicates} onChange={(e) => setImportDuplicates(e.target.checked)} /> Importar também os duplicados
              </label>
            ) : null}
            {isWa ? (
              <>
                <label className="flex min-h-11 items-start gap-3">
                  <input type="checkbox" className="mt-1 h-5 w-5" checked={confirmDates} onChange={(e) => setConfirmDates(e.target.checked)} /> Conferi a amostra: datas e quem enviou cada mensagem estão corretos.
                </label>
                <label className="flex min-h-11 items-start gap-3">
                  <input type="checkbox" className="mt-1 h-5 w-5" checked={analyzeAll} onChange={(e) => setAnalyzeAll(e.target.checked)} /> Analisar todo o histórico (padrão: só os últimos 7 dias geram alertas).
                </label>
              </>
            ) : null}
          </fieldset>
          <button type="button" className="btn btn-primary" disabled={commit.isPending || (isWa && !confirmDates) || !(counts.valid || (importDuplicates && counts.duplicate))} onClick={() => commit.mutate()}>
            {commit.isPending ? "Importando…" : "Confirmar importação"}
          </button>
        </section>
      ) : null}

      {result ? (
        <section className="card mb-4 border-[var(--color-accent)] p-4" aria-live="polite">
          <h2 className="mb-1 font-semibold">Resultado</h2>
          <p className="text-sm">
            {Object.entries(result.counts)
              .map(([k, v]) => `${k}: ${String(v)}`)
              .join(" · ")}
          </p>
          {result.errors?.length ? <p className="muted mt-1 text-xs">{result.errors.length} linha(s) não importada(s).</p> : null}
          <p className="muted mt-2 text-xs">Compare as contagens com a origem antes de apagar qualquer dado do app antigo.</p>
        </section>
      ) : null}

      <section className="card p-4">
        <h2 className="mb-2 font-semibold">Importações anteriores</h2>
        <History />
      </section>
    </>
  );
}
