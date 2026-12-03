import type { AllowEntry, Envelope } from "./api.js";
import type { RawMessage } from "./adapters/types.js";

export type ChatKind = "direct" | "group" | "status" | "broadcast" | "newsletter" | "unknown";

/** Classifies a chat id without reading any content. Unknown forms are never treated as direct. */
export function chatKind(chatId: string): ChatKind {
  if (chatId === "status@broadcast") return "status";
  if (chatId.endsWith("@g.us")) return "group";
  if (chatId.endsWith("@newsletter")) return "newsletter";
  if (chatId.endsWith("@broadcast")) return "broadcast";
  if (/^\d{6,20}@c\.us$/.test(chatId) || /^\d{6,30}@lid$/.test(chatId)) return "direct";
  return "unknown";
}

type Kind = Envelope["kind"];

/** Known adapter types. Anything else (protocol, revoked, ciphertext, notifications, ...) is dropped. */
const TYPE_MAP: Record<string, Kind> = {
  chat: "text",
  ptt: "audio",
  audio: "audio",
  image: "image",
  document: "document",
  reaction: "reaction",
  video: "other",
  sticker: "other",
  location: "other",
  vcard: "other",
  multi_vcard: "other",
  poll_creation: "other",
};

export const MAX_BODY = 20_000;

export type Decision = { accept: true; ref: string; kind: Kind; audio: boolean } | { accept: false; reason: string };

export class Allowlist {
  private readonly entries: Map<string, AllowEntry>;
  private readonly blocked: Set<string>;

  /**
   * `allDirect`: the owner chose to monitor every direct chat. Groups, broadcasts and status stay out
   * regardless (see `decide`), and any ref in `blocked` stays out even in that mode.
   */
  constructor(
    list: AllowEntry[],
    readonly allDirect = false,
    blocked: string[] = [],
  ) {
    this.entries = new Map(list.map((e) => [e.ref, e]));
    this.blocked = new Set(blocked);
  }

  get size(): number {
    return this.entries.size;
  }

  /** Nothing can be accepted: no listed chat and not monitoring all direct chats. */
  get empty(): boolean {
    return this.entries.size === 0 && !this.allDirect;
  }

  get(ref: string): AllowEntry | undefined {
    return this.entries.get(ref);
  }

  isBlocked(ref: string): boolean {
    return this.blocked.has(ref);
  }

  has(ref: string): boolean {
    if (this.blocked.has(ref)) return false;
    return this.entries.has(ref) || this.allDirect;
  }

  /** The ref to file this chat under, or undefined when it may not be collected. */
  pick(refs: string[]): string | undefined {
    if (refs.some((r) => this.blocked.has(r))) return undefined;
    return refs.find((r) => this.entries.has(r)) ?? (this.allDirect ? refs[0] : undefined);
  }
}

/**
 * Decides whether a message may be collected. Order matters: chat kind and type are checked from
 * metadata, then the chat is resolved against the owner's allowlist. Content is not read here.
 */
export async function decide(m: RawMessage, allow: Allowlist, resolveRefs: (chatId: string) => Promise<string[]>): Promise<Decision> {
  if (m.isStatus || m.isBroadcast) return { accept: false, reason: "not_direct_chat" };
  const ck = chatKind(m.chatId);
  if (ck !== "direct") return { accept: false, reason: ck === "unknown" ? "unknown_chat" : "not_direct_chat" };
  const kind = TYPE_MAP[m.type];
  if (!kind) return { accept: false, reason: "unsupported_type" };
  if (allow.empty) return { accept: false, reason: "contact_not_allowed" };
  let refs: string[];
  try {
    refs = await resolveRefs(m.chatId);
  } catch {
    return { accept: false, reason: "ref_unresolved" };
  }
  const ref = allow.pick(refs);
  if (!ref) return { accept: false, reason: "contact_not_allowed" };
  return { accept: true, ref, kind, audio: kind === "audio" && !m.isViewOnce && Boolean(allow.get(ref)?.audio) };
}

/** Builds the envelope for an accepted message. Only text and reactions carry a body. */
export async function buildEnvelope(m: RawMessage, d: Extract<Decision, { accept: true }>, connectionId: string): Promise<Envelope> {
  const body = d.kind === "text" || d.kind === "reaction" ? m.readBody().slice(0, MAX_BODY) : null;
  let name = "";
  try {
    name = (await m.readChatName()).trim();
  } catch {
    name = "";
  }
  let reply: string | null = null;
  try {
    reply = await m.readQuotedId();
  } catch {
    reply = null;
  }
  return {
    schema_version: "1.0",
    source: "whatsapp_web",
    connection_id: connectionId,
    external_id: m.id.slice(0, 512),
    contact_external_ref: d.ref,
    chat_kind: "direct",
    direction: m.fromMe ? "outgoing" : "incoming",
    occurred_at: new Date(m.timestamp * 1000).toISOString(),
    kind: d.kind,
    body: body === "" ? null : body,
    reply_to_external_id: reply ? reply.slice(0, 512) : null,
    media_ref: null,
    contact_name: name ? name.slice(0, 120) : null,
  };
}
