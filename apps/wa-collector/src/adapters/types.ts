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
  downloadAudio(maxBytes: number): Promise<{ mimetype: string; data: Buffer } | null>;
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

/** start/stop/logout plus events (onMessage/onStatus/onQr), as described in docs/04. Read-only: no send APIs. */
export interface WaAdapter {
  readonly version: string;
  start(events: AdapterEvents): Promise<void>;
  stop(): Promise<void>;
  /** Unlinks the device and deletes the local session. */
  logout(): Promise<void>;
  /** Identifiers under which this chat may appear in the owner's allowlist (phone form first). */
  resolveRefs(chatId: string): Promise<string[]>;
}
