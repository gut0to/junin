import type { ChatEntry, CollectorConfig, Envelope, Heartbeat, IngestResult } from "../src/api.js";
import { ApiError } from "../src/api.js";
import type { AdapterEvents, ChatSummary, RawMessage, WaAdapter } from "../src/adapters/types.js";
import type { Logger } from "../src/log.js";

export const ALLOWED = "5511900000001@c.us";
export const AUDIO_OK = "5511900000002@c.us";
export const CONN = "00000000-0000-4000-8000-000000000001";

export function cfg(over: Partial<CollectorConfig> = {}): CollectorConfig {
  return {
    connection_id: CONN,
    desired_state: "running",
    allowlist: [
      { ref: ALLOWED, audio: false },
      { ref: AUDIO_OK, audio: true },
    ],
    audio_enabled: true,
    max_media_bytes: 1024,
    max_media_seconds: 600,
    ...over,
  };
}

let n = 0;
export function msg(over: Partial<RawMessage> & { body?: string } = {}): RawMessage & { bodyReads: number } {
  const { body = "Olá, tudo certo com a parcela A?", ...rest } = over;
  const m = {
    id: `false_${ALLOWED}_MSG${++n}`,
    chatId: ALLOWED,
    fromMe: false,
    timestamp: 1_764_720_000,
    type: "chat",
    isStatus: false,
    isBroadcast: false,
    isViewOnce: false,
    durationSeconds: null,
    bodyReads: 0,
    readBody(): string {
      m.bodyReads++;
      return body;
    },
    readQuotedId: () => Promise.resolve(null),
    readChatName: () => Promise.resolve("Contato Fictício"),
    downloadAudio: () => Promise.resolve({ mimetype: "audio/ogg; codecs=opus", data: Buffer.from("OggS-ficticio") }),
    ...rest,
  };
  return m;
}

export class FakeAdapter implements WaAdapter {
  readonly version = "fake@1";
  events: AdapterEvents | null = null;
  started = 0;
  stopped = 0;
  loggedOut = 0;
  failStart = false;
  lid: Record<string, string> = {};
  chats: ChatSummary[] = [];
  listCalls = 0;

  start(events: AdapterEvents): Promise<void> {
    this.started++;
    this.events = events;
    return this.failStart ? Promise.reject(new Error("boom")) : Promise.resolve();
  }
  stop(): Promise<void> {
    this.stopped++;
    return Promise.resolve();
  }
  logout(): Promise<void> {
    this.loggedOut++;
    return Promise.resolve();
  }
  resolveRefs(chatId: string): Promise<string[]> {
    const pn = this.lid[chatId];
    return Promise.resolve(pn ? [pn, chatId] : [chatId]);
  }
  listChats(limit: number): Promise<ChatSummary[]> {
    this.listCalls++;
    return Promise.resolve(this.chats.slice(0, limit));
  }
  /** Messages the phone holds; returned by `recentMessages` as history after a reconnect. */
  history: RawMessage[] = [];
  recentMessages(sinceEpochSec: number): Promise<RawMessage[]> {
    return Promise.resolve(this.history.filter((m) => m.timestamp >= sinceEpochSec));
  }
}

export class FakeApi {
  config: CollectorConfig = cfg();
  configError: ApiError | null = null;
  down = false;
  ingested: Envelope[] = [];
  heartbeats: Heartbeat[] = [];
  qrs: Array<string | null> = [];
  audio: Array<{ externalId: string; mime: string; size: number }> = [];
  reject: Record<string, string> = {};
  chatLists: ChatEntry[][] = [];

  getConfig(): Promise<CollectorConfig> {
    if (this.configError) return Promise.reject(this.configError);
    return Promise.resolve(structuredClone(this.config));
  }
  heartbeat(hb: Heartbeat): Promise<{ desired_state: CollectorConfig["desired_state"] }> {
    if (this.down) return Promise.reject(new ApiError(0, "network_unavailable"));
    this.heartbeats.push(hb);
    if (hb.logged_out && this.config.desired_state === "logout") this.config.desired_state = "stopped";
    return Promise.resolve({ desired_state: this.config.desired_state });
  }
  postQr(_c: string, qr: string | null): Promise<void> {
    this.qrs.push(qr);
    return Promise.resolve();
  }
  ingest(envs: Envelope[]): Promise<IngestResult[]> {
    if (this.down) return Promise.reject(new ApiError(503, "unavailable"));
    return Promise.resolve(
      envs.map((e) => {
        const code = this.reject[e.contact_external_ref];
        if (code) return { external_id: e.external_id, status: "rejected" as const, code, message_id: null };
        const dup = this.ingested.some((x) => x.external_id === e.external_id);
        if (!dup) this.ingested.push(e);
        return { external_id: e.external_id, status: dup ? ("duplicate" as const) : ("created" as const), code: null, message_id: dup ? null : "m" };
      }),
    );
  }
  postChats(_c: string, chats: ChatEntry[]): Promise<void> {
    this.chatLists.push(chats);
    return Promise.resolve();
  }
  uploadAudio(_c: string, externalId: string, _d: number | null, mime: string, data: Buffer): Promise<void> {
    this.audio.push({ externalId, mime, size: data.length });
    return Promise.resolve();
  }
}

export class MemoryLog implements Logger {
  lines: string[] = [];
  log(level: string, event: string, fields: Record<string, unknown> = {}): void {
    this.lines.push(JSON.stringify({ level, event, ...fields }));
  }
}
