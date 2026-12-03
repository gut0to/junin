"use client";

import { AlertTriangle, Loader2, RefreshCw, WifiOff, X } from "lucide-react";
import { type ReactNode, useEffect, useId, useRef } from "react";

import { ApiError, errorMessage } from "@/lib/api";

export function PageHeader({ title, subtitle, actions }: { title: string; subtitle?: ReactNode; actions?: ReactNode }) {
  return (
    <header className="mb-6 flex flex-wrap items-end justify-between gap-x-6 gap-y-3">
      <div className="min-w-0 flex-1 basis-72">
        <h1 className="text-[1.75rem] font-medium leading-tight tracking-[-0.01em]">{title}</h1>
        {subtitle ? <p className="muted mt-1 max-w-prose text-sm">{subtitle}</p> : null}
      </div>
      {actions ? <div className="flex flex-wrap items-center gap-2">{actions}</div> : null}
    </header>
  );
}

export function Loading({ label = "Carregando…" }: { label?: string }) {
  return (
    <div role="status" className="muted flex items-center gap-2 py-8 text-sm">
      <Loader2 aria-hidden className="h-4 w-4 animate-spin" /> {label}
    </div>
  );
}

export function ErrorState({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const offline = error instanceof ApiError && error.code === "network_error";
  return (
    <div role="alert" className="card flex flex-col items-start gap-3 border-[var(--color-urgent)] p-4">
      <div className="flex items-center gap-2 font-semibold">
        {offline ? <WifiOff aria-hidden className="h-5 w-5" /> : <AlertTriangle aria-hidden className="h-5 w-5 text-[var(--color-urgent)]" />}
        {offline ? "Sem conexão" : "Não foi possível carregar"}
      </div>
      <p className="muted text-sm">{errorMessage(error)}</p>
      {onRetry ? (
        <button type="button" className="btn btn-secondary" onClick={onRetry}>
          <RefreshCw aria-hidden className="h-4 w-4" /> Tentar novamente
        </button>
      ) : null}
    </div>
  );
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="card px-6 py-8 text-center">
      <p className="font-medium">{title}</p>
      {children ? <div className="muted mt-1 text-sm">{children}</div> : null}
    </div>
  );
}

export function Field({ label, hint, error, children }: { label: string; hint?: string; error?: string | null; children: (id: string) => ReactNode }) {
  const id = useId();
  return (
    <div className="mb-3">
      <label htmlFor={id} className="label">
        {label}
      </label>
      {children(id)}
      {hint ? <p className="muted mt-1 text-xs">{hint}</p> : null}
      {error ? (
        <p role="alert" className="mt-1 text-xs font-medium text-[var(--color-urgent)]">
          {error}
        </p>
      ) : null}
    </div>
  );
}

export function Dialog({ open, title, onClose, children, wide }: { open: boolean; title: string; onClose: () => void; children: ReactNode; wide?: boolean }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    if (open && !el.open) el.showModal();
    if (!open && el.open) el.close();
  }, [open]);
  return (
    <dialog
      ref={ref}
      aria-label={title}
      onClose={onClose}
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
      className={`card m-auto w-[calc(100%-1.5rem)] rounded-2xl p-0 text-[var(--fg)] shadow-[0_16px_48px_rgb(0_0_0/0.24)] backdrop:bg-black/50 ${wide ? "max-w-2xl" : "max-w-lg"}`}
    >
      {open ? (
        <div className="max-h-[85vh] overflow-y-auto p-6">
          <div className="mb-5 flex items-start justify-between gap-3">
            <h2 className="pt-2 text-xl font-medium leading-snug">{title}</h2>
            <button type="button" className="btn btn-ghost -mr-2 -mt-1 shrink-0 px-0" onClick={onClose} aria-label="Fechar">
              <X aria-hidden className="h-5 w-5" strokeWidth={1.75} />
            </button>
          </div>
          {children}
        </div>
      ) : null}
    </dialog>
  );
}

export function ConfirmDialog({
  open,
  title,
  message,
  confirmLabel,
  danger,
  busy,
  onConfirm,
  onClose,
}: {
  open: boolean;
  title: string;
  message: ReactNode;
  confirmLabel: string;
  danger?: boolean;
  busy?: boolean;
  onConfirm: () => void;
  onClose: () => void;
}) {
  return (
    <Dialog open={open} title={title} onClose={onClose}>
      <div className="mb-5 text-sm">{message}</div>
      <div className="flex justify-end gap-2">
        <button type="button" className="btn btn-secondary" onClick={onClose}>
          Cancelar
        </button>
        <button type="button" className={`btn ${danger ? "btn-danger" : "btn-primary"}`} disabled={busy} onClick={onConfirm}>
          {confirmLabel}
        </button>
      </div>
    </Dialog>
  );
}

const BAND_DOT: Record<string, string> = {
  critical: "text-[var(--color-urgent)]",
  high: "text-[var(--color-warn)]",
  moderate: "text-[var(--color-accent)]",
  low: "text-[var(--fg-muted)] opacity-60",
};
const BAND_LABEL: Record<string, string> = { critical: "Crítico", high: "Alta", moderate: "Moderada", low: "Baixa" };

/** Priority as a colored dot plus a word, so a list of them stays quiet. */
export function BandBadge({ band }: { band: string }) {
  return (
    <span className="inline-flex items-center gap-1.5 whitespace-nowrap text-xs font-medium">
      <span aria-hidden className={`dot ${BAND_DOT[band] ?? ""}`} />
      {BAND_LABEL[band] ?? band}
    </span>
  );
}

const STATUS_TONE: Record<string, string> = {
  ready: "ok",
  connected: "ok",
  ok: "ok",
  accepted: "ok",
  degraded: "warn",
  connecting: "warn",
  awaiting_qr: "warn",
  pending: "warn",
  error: "bad",
  failed: "bad",
  disconnected: "bad",
  dead: "bad",
};
const STATUS_LABEL: Record<string, string> = {
  ready: "Conectado",
  connected: "Conectado",
  ok: "OK",
  degraded: "Degradado",
  connecting: "Conectando",
  awaiting_qr: "Aguardando QR",
  disconnected: "Desconectado",
  error: "Erro",
  disabled: "Desativado",
  rules: "Regras",
  provider: "Provedor de IA",
  configured: "Configurado",
  not_configured: "Não configurado",
};

export function StatusBadge({ status, label }: { status: string; label?: string }) {
  const tone = STATUS_TONE[status] ?? "neutral";
  const dot = tone === "ok" ? "text-[var(--color-accent)]" : tone === "warn" ? "text-[var(--color-warn)]" : tone === "bad" ? "text-[var(--color-urgent)]" : "text-[var(--fg-muted)] opacity-60";
  return (
    <span className="inline-flex items-center gap-1.5 text-xs">
      <span aria-hidden className={`dot ${dot}`} />
      {label ?? STATUS_LABEL[status] ?? status}
    </span>
  );
}

export function Tabs<T extends string>({ value, options, onChange, label }: { value: T; options: { value: T; label: string; count?: number }[]; onChange: (v: T) => void; label: string }) {
  return (
    <div role="tablist" aria-label={label} className="mb-5 flex gap-1 overflow-x-auto overflow-y-hidden shadow-[inset_0_-1px_0_var(--border)] [scrollbar-width:none]">
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          role="tab"
          aria-selected={value === o.value}
          onClick={() => onChange(o.value)}
          className={`flex min-h-11 items-center gap-2 whitespace-nowrap border-b-2 px-3 text-sm font-medium transition-colors ${value === o.value ? "border-[var(--color-accent)] text-[var(--fg)]" : "muted border-transparent hover:text-[var(--fg)]"}`}
        >
          {o.label}
          {o.count ? <span className="count">{o.count}</span> : null}
        </button>
      ))}
    </div>
  );
}

export function LoadMore({ hasMore, loading, onClick }: { hasMore: boolean; loading: boolean; onClick: () => void }) {
  if (!hasMore) return null;
  return (
    <div className="mt-4 flex justify-center">
      <button type="button" className="btn btn-secondary" disabled={loading} onClick={onClick}>
        {loading ? "Carregando…" : "Carregar mais"}
      </button>
    </div>
  );
}
