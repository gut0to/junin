"use client";

import { createContext, type FormEvent, type ReactNode, useCallback, useContext, useRef, useState } from "react";

import { ApiError, api, errorMessage } from "@/lib/api";

import { Dialog, Field } from "./ui";

type Run = <T>(fn: () => Promise<T>) => Promise<T>;

const Ctx = createContext<Run>((fn) => fn());

/**
 * Sensitive operations (export, delete, QR, tokens) need a recent password.
 * `withReauth(fn)` runs `fn`; on `reauth_required` it asks for the password,
 * calls /auth/reauth and retries once.
 */
export function ReauthProvider({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState(false);
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const pending = useRef<{ resolve: () => void; reject: (e: unknown) => void } | null>(null);

  const ask = useCallback(
    () =>
      new Promise<void>((resolve, reject) => {
        pending.current = { resolve, reject };
        setPassword("");
        setError(null);
        setOpen(true);
      }),
    [],
  );

  const run: Run = useCallback(
    async (fn) => {
      try {
        return await fn();
      } catch (err) {
        if (!(err instanceof ApiError && err.code === "reauth_required")) throw err;
        await ask();
        return fn();
      }
    },
    [ask],
  );

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api.post("/auth/reauth", { password });
      setOpen(false);
      pending.current?.resolve();
      pending.current = null;
    } catch (err) {
      setError(err instanceof ApiError && err.status === 401 ? "Senha incorreta." : errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const cancel = () => {
    setOpen(false);
    pending.current?.reject(new ApiError(403, "reauth_cancelled", "Operação cancelada: a senha não foi confirmada."));
    pending.current = null;
  };

  return (
    <Ctx.Provider value={run}>
      {children}
      <Dialog open={open} title="Confirme sua senha" onClose={cancel}>
        <form onSubmit={submit} noValidate>
          <p className="muted mb-3 text-sm">Esta é uma operação sensível. Por segurança, digite sua senha novamente.</p>
          <Field label="Senha">
            {(id) => <input id={id} type="password" autoComplete="current-password" className="input" value={password} onChange={(e) => setPassword(e.target.value)} autoFocus />}
          </Field>
          {error ? (
            <p role="alert" className="mb-3 text-sm font-medium text-[var(--color-urgent)]">
              {error}
            </p>
          ) : null}
          <div className="flex justify-end gap-2">
            <button type="button" className="btn btn-secondary" onClick={cancel}>
              Cancelar
            </button>
            <button type="submit" className="btn btn-primary" disabled={busy || !password}>
              Confirmar
            </button>
          </div>
        </form>
      </Dialog>
    </Ctx.Provider>
  );
}

export function useReauth(): Run {
  return useContext(Ctx);
}
