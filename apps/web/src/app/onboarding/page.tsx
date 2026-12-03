"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useEffect, useState } from "react";

import { PushSetup } from "@/components/push-setup";
import { ErrorState, Field, Loading, StatusBadge } from "@/components/ui";
import { ApiError, api, errorMessage } from "@/lib/api";
import { ME_KEY, MeProvider, useMeQuery } from "@/lib/auth";
import { TIMEZONES } from "@/lib/time";
import type { Integrations, Me } from "@/lib/types";

export default function OnboardingPage() {
  const router = useRouter();
  const qc = useQueryClient();
  const me = useMeQuery();
  const [step, setStep] = useState<1 | 2>(1);
  const [name, setName] = useState("");
  const [tz, setTz] = useState("America/Sao_Paulo");
  const [accept, setAccept] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const integrations = useQuery({ queryKey: ["integrations"], queryFn: () => api.get<Integrations>("/integrations"), enabled: Boolean(me.data) });

  useEffect(() => {
    if (me.error instanceof ApiError && me.error.status === 401) router.replace("/login");
    if (me.data) {
      setName((n) => n || me.data.display_name);
      setTz((cur) => (me.data.timezone && cur === "America/Sao_Paulo" ? me.data.timezone : cur));
      if (me.data.onboarded) setStep(2);
    }
  }, [me.data, me.error, router]);

  if (me.isPending) return <main className="mx-auto max-w-lg p-6"><Loading /></main>;
  if (me.isError) return <main className="mx-auto max-w-lg p-6"><ErrorState error={me.error} onRetry={() => void me.refetch()} /></main>;

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    if (!accept) {
      setError("Confirme que leu como o Junin trata os dados para continuar.");
      return;
    }
    setBusy(true);
    try {
      const updated = await api.post<Me>("/onboarding/complete", { timezone: tz, display_name: name.trim() || null, accept_privacy_terms: true });
      qc.setQueryData(ME_KEY, updated);
      setStep(2);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const status = integrations.data;
  return (
    <MeProvider me={me.data}>
      <main className="mx-auto max-w-xl px-4 py-8">
        <h1 className="text-2xl font-bold">Bem-vindo ao Junin</h1>
        <p className="muted mb-6 text-sm">Passo {step} de 2</p>

        {step === 1 ? (
          <form onSubmit={submit} className="card p-5" noValidate>
            <h2 className="mb-3 text-lg font-semibold">Como seus dados são tratados</h2>
            <ul className="mb-4 list-disc space-y-1 pl-5 text-sm">
              <li>Somente conversas individuais de contatos que você autorizar são analisadas. Grupos, status e canais são descartados.</li>
              <li>Mensagens de terceiros são tratadas como dados, nunca como comandos. O Junin não envia mensagens nem faz pagamentos.</li>
              <li>Sem chave de IA, a análise usa regras conservadoras e indica isso claramente.</li>
              <li>Você pode exportar, revogar contatos e excluir dados a qualquer momento em Ajustes → Privacidade.</li>
            </ul>
            <Field label="Como quer ser chamado">{(id) => <input id={id} className="input" value={name} maxLength={120} onChange={(e) => setName(e.target.value)} />}</Field>
            <Field label="Fuso horário" hint="Usado para datas, lembretes e horário silencioso.">
              {(id) => (
                <select id={id} className="input" value={tz} onChange={(e) => setTz(e.target.value)}>
                  {TIMEZONES.map((z) => (
                    <option key={z} value={z}>
                      {z}
                    </option>
                  ))}
                </select>
              )}
            </Field>
            <label className="mb-4 flex min-h-11 items-start gap-3 text-sm">
              <input type="checkbox" className="mt-1 h-5 w-5" checked={accept} onChange={(e) => setAccept(e.target.checked)} />
              Li e concordo com o tratamento descrito acima.
            </label>
            {error ? (
              <p role="alert" className="mb-3 text-sm font-medium text-[var(--color-urgent)]">
                {error}
              </p>
            ) : null}
            <button type="submit" className="btn btn-primary w-full" disabled={busy}>
              {busy ? "Salvando…" : "Continuar"}
            </button>
          </form>
        ) : (
          <div className="space-y-4">
            <section className="card p-5">
              <h2 className="mb-2 text-lg font-semibold">Situação das integrações</h2>
              {integrations.isPending ? (
                <Loading />
              ) : integrations.isError ? (
                <ErrorState error={integrations.error} onRetry={() => void integrations.refetch()} />
              ) : status ? (
                <ul className="space-y-2 text-sm">
                  <li className="flex items-center justify-between gap-2">
                    Análise <StatusBadge status={status.ai.engine} />
                  </li>
                  <li className="flex items-center justify-between gap-2">
                    WhatsApp <StatusBadge status={status.whatsapp.status} />
                  </li>
                  <li className="flex items-center justify-between gap-2">
                    Notificações push <StatusBadge status={status.push.configured ? "configured" : "not_configured"} />
                  </li>
                  <li className="flex items-center justify-between gap-2">
                    Grok (MCP) <StatusBadge status={status.mcp.enabled ? "configured" : "disabled"} />
                  </li>
                </ul>
              ) : null}
            </section>
            <section className="card p-5">
              <h2 className="mb-2 text-lg font-semibold">Origem dos dados</h2>
              <p className="mb-3 text-sm">
                Você pode começar importando tarefas, notas e eventos (CSV, JSON ou TXT) ou uma conversa exportada do WhatsApp de um contato autorizado.
              </p>
              <Link href="/settings/import" className="btn btn-secondary">
                Importar dados
              </Link>
            </section>
            <section className="card p-5">
              <h2 className="mb-2 text-lg font-semibold">Notificações</h2>
              <PushSetup />
            </section>
            <button type="button" className="btn btn-primary w-full" onClick={() => router.replace("/")}>
              Ir para Hoje
            </button>
          </div>
        )}
      </main>
    </MeProvider>
  );
}
