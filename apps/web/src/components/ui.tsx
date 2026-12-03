"use client";

import { AlertTriangle, Loader2, RefreshCw, WifiOff } from "lucide-react";
import { type ReactNode, useEffect, useId, useRef } from "react";

import { ApiError, errorMessage } from "@/lib/api";

export function PageHeader({ title, subtitle, actions }: { title: string; subtitle?: ReactNode; actions?: ReactNode }) {
  return (
    <header className="mb-4 flex flex-wrap items-start justify-between gap-3">
      <div className="min-w-0">
        <h1 className="text-2xl font-bold tracking-tight">{title}</h1>
        {subtitle ? <p className="muted mt-1 text-sm">{subtitle}</p> : null}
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
    <div className="card p-6 text-center">
      <p className="font-semibold">{title}</p>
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
      className={`card m-auto w-[calc(100%-1.5rem)] p-0 text-[var(--fg)] backdrop:bg-black/40 ${wide ? "max-w-2xl" : "max-w-lg"}`}
    >
      {open ? (
        <div className="max-h-[85vh] overflow-y-auto p-5">
          <div className="mb-4 flex items-center justify-between gap-2">
            <h2 className="text-lg font-bold">{title}</h2>
            <button type="button" className="btn btn-ghost" onClick={onClose} aria-label="Fechar">
              ✕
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

const BAND_STYLE: Record<string, string> = {
  critical: "border-[var(--color-urgent)] bg-[var(--color-urgent-soft)] text-[var(--color-urgent)]",
  high: "border-[var(--color-warn)] bg-[var(--color-warn-soft)] text-[var(--color-warn)]",
  moderate: "border-[var(--color-accent)] bg-[var(--color-accent-soft)] text-[var(--color-brand)]",
  low: "border-[var(--border)] muted",
};
const BAND_LABEL: Record<string, string> = { critical: "Crítico", high: "Alta", moderate: "Moderada", low: "Baixa" };

export function BandBadge({ band }: { band: string }) {
  return <span className={`chip ${BAND_STYLE[band] ?? ""}`}>{BAND_LABEL[band] ?? band}</span>;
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
  const cls =
    tone === "ok"
      ? "border-[var(--color-accent)] bg-[var(--color-accent-soft)] text-[var(--color-brand)]"
      : tone === "warn"
        ? "border-[var(--color-warn)] bg-[var(--color-warn-soft)] text-[var(--color-warn)]"
        : tone === "bad"
          ? "border-[var(--color-urgent)] bg-[var(--color-urgent-soft)] text-[var(--color-urgent)]"
          : "muted";
  return <span className={`chip ${cls}`}>{label ?? STATUS_LABEL[status] ?? status}</span>;
}

export function Tabs<T extends string>({ value, options, onChange, label }: { value: T; options: { value: T; label: string; count?: number }[]; onChange: (v: T) => void; label: string }) {
  return (
    <div role="tablist" aria-label={label} className="mb-4 flex gap-1 overflow-x-auto pb-1">
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          role="tab"
          aria-selected={value === o.value}
          onClick={() => onChange(o.value)}
          className={`btn whitespace-nowrap ${value === o.value ? "btn-primary" : "btn-ghost"}`}
        >
          {o.label}
          {o.count ? <span className="chip border-current">{o.count}</span> : null}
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
