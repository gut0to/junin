import type { ConnStatus } from "../api.js";

/** Adapter-neutral view of a message. Content is behind lazy readers, called only after the allowlist check. */
export interface RawMessage {
  id: string;
  /** Remote chat id as reported by the adapter (e.g. `<digits>@c.us`, `<id>@lid`, `<id>@g.us`). */
  chatId: string;
  fromMe: boolean;
  /** Seconds since epoch. */
  timestamp: number;
  /** Adapter-native message type (e.g. `chat`, `ptt`). */
  type: string;
  isStatus: boolean;
  isBroadcast: boolean;
  isViewOnce: boolean;
  durationSeconds: number | null;
  readBody(): string;
  readQuotedId(): Promise<string | null>;
  /** Name of the chat as the owner sees it (contact name or number). */
  readChatName(): Promise<string>;
  downloadAudio(maxBytes: number): Promise<{ mimetype: string; data: Buffer } | null>;
}

/** A direct chat the owner may choose to monitor. Name and recency only: never message content. */
export interface ChatSummary {
  /** Phone form (`<digits>@c.us`) when resolvable, else the adapter id. */
  ref: string;
  name: string;
  /** Seconds since epoch of the last activity, if known. */
  lastAt: number | null;
}

export interface StatusInfo {
  errorCode?: string;
  loggedOut?: boolean;
}

export interface AdapterEvents {
  onMessage(m: RawMessage): void;
  onStatus(status: ConnStatus, info?: StatusInfo): void;
  onQr(qr: string): void;
}

/** start/stop/logout plus events (onMessage/onStatus/onQr). Read-only: no send APIs. */
export interface WaAdapter {
  readonly version: string;
  start(events: AdapterEvents): Promise<void>;
  stop(): Promise<void>;
  /** Unlinks the device and deletes the local session. */
  logout(): Promise<void>;
  /** Identifiers under which this chat may appear in the owner's allowlist (phone form first). */
  resolveRefs(chatId: string): Promise<string[]>;
  /** Recent direct chats (no groups, broadcasts or status), newest first, for the owner's picker. */
  listChats(limit: number): Promise<ChatSummary[]>;
  /** Messages of recent direct chats since `sinceEpochSec`, oldest first, to recover what arrived while down. */
  recentMessages(sinceEpochSec: number, chatLimit: number, perChat: number): Promise<RawMessage[]>;
}
