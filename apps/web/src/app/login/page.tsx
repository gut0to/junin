"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { type FormEvent, Suspense, useState } from "react";

import { Field } from "@/components/ui";
import { ApiError, api, errorMessage, setCsrfToken } from "@/lib/api";
import { ME_KEY } from "@/lib/auth";
import type { Me } from "@/lib/types";

function safeNext(raw: string | null): string {
  // Only same-app relative paths: never redirect to another origin.
  if (!raw || !raw.startsWith("/") || raw.startsWith("//") || raw.startsWith("/\\")) return "/";
  return raw;
}

function LoginForm() {
  const router = useRouter();
  const qc = useQueryClient();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    if (!email.trim() || !password) {
      setError("Informe e-mail e senha.");
      return;
    }
    setBusy(true);
    try {
      const me = await api.post<Me>("/auth/login", { email: email.trim(), password });
      setCsrfToken(me.csrf_token);
      qc.setQueryData(ME_KEY, me);
      const next = safeNext(new URLSearchParams(window.location.search).get("next"));
      router.replace(me.onboarded ? next : "/onboarding");
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) setError("E-mail ou senha incorretos.");
      else if (err instanceof ApiError && err.status === 429) setError("Muitas tentativas. Aguarde alguns minutos e tente de novo.");
      else setError(errorMessage(err));
      setBusy(false);
    }
  };

  return (
    <form onSubmit={submit} noValidate className="card p-6">
      <Field label="E-mail">{(id) => <input id={id} type="email" autoComplete="username" className="input" value={email} onChange={(e) => setEmail(e.target.value)} required />}</Field>
      <Field label="Senha">
        {(id) => <input id={id} type="password" autoComplete="current-password" className="input" value={password} onChange={(e) => setPassword(e.target.value)} required />}
      </Field>
      {error ? (
        <p role="alert" className="mb-3 text-sm font-medium text-[var(--color-urgent)]">
          {error}
        </p>
      ) : null}
      <button type="submit" className="btn btn-primary w-full" disabled={busy}>
        {busy ? "Entrando…" : "Entrar"}
      </button>
      <p className="muted mt-4 text-xs">
        Esqueceu a senha? A recuperação é feita pelo administrador do servidor com o comando <code>junin reset-password</code> (veja o README).
      </p>
    </form>
  );
}

export default function LoginPage() {
  return (
    <main className="mx-auto flex min-h-screen max-w-sm flex-col justify-center px-4 py-10">
      <div className="mb-6 flex items-center gap-3">
        <img src="/icons/icon.svg" alt="" width={44} height={44} />
        <div>
          <h1 className="text-2xl font-semibold">Junin</h1>
          <p className="muted text-sm">Entre para ver seu dia.</p>
        </div>
      </div>
      <Suspense>
        <LoginForm />
      </Suspense>
    </main>
  );
}
