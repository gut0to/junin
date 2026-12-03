"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { api, errorMessage } from "@/lib/api";

import { useToast } from "./toast";
import { StatusBadge } from "./ui";

interface PushConfig {
  enabled: boolean;
  vapid_public_key: string | null;
}
interface Sub {
  id: string;
  user_agent: string | null;
  created_at: string;
  last_success_at: string | null;
}

function b64urlToBytes(b64: string): Uint8Array<ArrayBuffer> {
  const pad = "=".repeat((4 - (b64.length % 4)) % 4);
  const raw = atob((b64 + pad).replace(/-/g, "+").replace(/_/g, "/"));
  const out = new Uint8Array(new ArrayBuffer(raw.length));
  for (let i = 0; i < raw.length; i += 1) out[i] = raw.charCodeAt(i);
  return out;
}

function bytesToB64url(buf: ArrayBuffer | null): string {
  if (!buf) return "";
  let s = "";
  for (const b of new Uint8Array(buf)) s += String.fromCharCode(b);
  return btoa(s).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

function detectEnv(): { support: "yes" | "no"; standalone: boolean; ios: boolean; permission: NotificationPermission } {
  if (typeof window === "undefined") return { support: "no", standalone: false, ios: false, permission: "default" };
  const ok = "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;
  return {
    support: ok ? "yes" : "no",
    ios: /iphone|ipad|ipod/i.test(navigator.userAgent),
    standalone: window.matchMedia("(display-mode: standalone)").matches || (navigator as Navigator & { standalone?: boolean }).standalone === true,
    permission: "Notification" in window ? Notification.permission : "default",
  };
}

export function PushSetup() {
  const toast = useToast();
  const qc = useQueryClient();
  const [env] = useState(detectEnv);
  const { support, standalone, ios } = env;
  const [permission, setPermission] = useState<NotificationPermission>(env.permission);
  const [busy, setBusy] = useState(false);

  const config = useQuery({ queryKey: ["push", "config"], queryFn: () => api.get<PushConfig>("/push/config") });
  const subs = useQuery({ queryKey: ["push", "subs"], queryFn: () => api.get<Sub[]>("/push/subscriptions") });

  const enable = async () => {
    // Called only from an explicit click: browsers (and iOS) require a user gesture.
    if (!config.data?.vapid_public_key) return;
    setBusy(true);
    try {
      const perm = await Notification.requestPermission();
      setPermission(perm);
      if (perm !== "granted") {
        toast("Permissão de notificação não concedida. O Inbox continua funcionando.", "error");
        return;
      }
      const reg = await navigator.serviceWorker.register("/sw.js", { scope: "/" });
      await navigator.serviceWorker.ready;
      const existing = await reg.pushManager.getSubscription();
      const sub = existing ?? (await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: b64urlToBytes(config.data.vapid_public_key) }));
      await api.post("/push/subscriptions", { endpoint: sub.endpoint, keys: { p256dh: bytesToB64url(sub.getKey("p256dh")), auth: bytesToB64url(sub.getKey("auth")) } });
      toast("Notificações ativadas neste dispositivo.");
      void qc.invalidateQueries({ queryKey: ["push"] });
    } catch (err) {
      toast(errorMessage(err), "error");
    } finally {
      setBusy(false);
    }
  };

  const test = async () => {
    setBusy(true);
    try {
      const r = await api.post<{ push_deliveries: number; note: string }>("/push/test");
      toast(r.push_deliveries ? r.note : "Nenhum dispositivo ativo recebeu o teste.");
    } catch (err) {
      toast(errorMessage(err), "error");
    } finally {
      setBusy(false);
    }
  };

  const remove = async (id: string) => {
    try {
      await api.del(`/push/subscriptions/${id}`);
      const reg = await navigator.serviceWorker?.getRegistration();
      const local = await reg?.pushManager.getSubscription();
      await local?.unsubscribe();
      toast("Dispositivo removido.");
      void qc.invalidateQueries({ queryKey: ["push"] });
    } catch (err) {
      toast(errorMessage(err), "error");
    }
  };

  if (config.isPending) return <p className="muted text-sm">Verificando…</p>;
  if (config.isError) return <p className="text-sm text-[var(--color-urgent)]">{errorMessage(config.error)}</p>;

  return (
    <div className="space-y-3 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        Servidor: <StatusBadge status={config.data.enabled ? "configured" : "not_configured"} label={config.data.enabled ? "Push configurado" : "Push não configurado"} />
        Este navegador:{" "}
        <StatusBadge
          status={permission === "granted" ? "ok" : permission === "denied" ? "error" : "pending"}
          label={support === "no" ? "Sem suporte" : permission === "granted" ? "Permitido" : permission === "denied" ? "Bloqueado" : "Não solicitado"}
        />
      </div>
      {!config.data.enabled ? <p className="muted">O administrador ainda não configurou as chaves VAPID. Os alertas continuam no Inbox.</p> : null}
      {ios && !standalone ? (
        <p className="rounded-lg bg-[var(--color-warn-soft)] p-3 text-[var(--color-warn)]">
          No iPhone (iOS 16.4 ou superior), push só funciona com o Junin instalado: toque em Compartilhar → “Adicionar à Tela de Início”, abra pelo ícone e volte aqui.
        </p>
      ) : null}
      {support === "no" && !ios ? <p className="muted">Este navegador não suporta Web Push. Use o Inbox ou outro navegador.</p> : null}
      {permission === "denied" ? <p className="muted">As notificações foram bloqueadas nas configurações do navegador. Libere por lá para ativar.</p> : null}
      <div className="flex flex-wrap gap-2">
        <button type="button" className="btn btn-primary" disabled={busy || !config.data.enabled || support !== "yes" || permission === "denied"} onClick={() => void enable()}>
          Ativar neste dispositivo
        </button>
        <button type="button" className="btn btn-secondary" disabled={busy || !config.data.enabled || !subs.data?.length} onClick={() => void test()}>
          Enviar teste
        </button>
      </div>
      {subs.data?.length ? (
        <ul className="divide-y divide-[var(--border)] rounded-lg border border-[var(--border)]">
          {subs.data.map((s) => (
            <li key={s.id} className="flex items-center justify-between gap-2 p-2">
              <span className="min-w-0 truncate">{s.user_agent ?? "Dispositivo"}</span>
              <button type="button" className="btn btn-ghost" onClick={() => void remove(s.id)}>
                Remover
              </button>
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}
