import type { Contact } from "./types";

export function contactState(c: Contact): { status: string; label: string } {
  if (c.blocked_at) return { status: "error", label: "Bloqueado" };
  if (c.allowed) return { status: "ok", label: c.audio_opt_in ? "Autorizado (texto e áudio)" : "Autorizado" };
  return { status: "disabled", label: "Não monitorado" };
}
