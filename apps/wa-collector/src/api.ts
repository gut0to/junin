import { mediaDigestBody, newNonce, nowSeconds, sign } from "./signing.js";

export type DesiredState = "running" | "stopped" | "logout";
export type ConnStatus = "awaiting_qr" | "connecting" | "ready" | "degraded" | "disconnected" | "error" | "disabled";

export interface AllowEntry {
  ref: string;
  audio: boolean;
}

export interface CollectorConfig {
  connection_id: string | null;
  desired_state: DesiredState;
  allowlist: AllowEntry[];
  audio_enabled: boolean;
  max_media_bytes?: number;
  max_media_seconds?: number;
  /** The owner has the chat picker open: send the recent chat list. */
  list_chats?: boolean;
  /** The owner chose to monitor every direct chat (never groups) except the refs in `blocklist`. */
  monitor_all_direct?: boolean;
  blocklist?: string[];
}

export interface ChatEntry {
  ref: string;
  name: string;
  last_at: string | null;
}

export interface Heartbeat {
  connection_id: string;
  status: ConnStatus;
  error_code?: string | null;
  adapter_version?: string | null;
  gap_started_at?: string | null;
  gap_ended_at?: string | null;
  logged_out?: boolean;
}

export interface Envelope {
  schema_version: "1.0";
  source: "whatsapp_web";
  connection_id: string;
  external_id: string;
  contact_external_ref: string;
  chat_kind: "direct";
  direction: "incoming" | "outgoing";
  occurred_at: string;
  kind: "text" | "audio" | "image" | "document" | "reaction" | "other";
  body: string | null;
  reply_to_external_id?: string | null;
  media_ref?: string | null;
  /** Chat name, so a contact first seen in "monitor all" mode gets a readable name. */
  contact_name?: string | null;
}

export interface IngestResult {
  external_id: string;
  status: "created" | "duplicate" | "rejected";
  code: string | null;
  message_id: string | null;
}

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
  ) {
    super(`api_error_${status}_${code}`);
  }

  /** Worth retrying later (spool) rather than dropping. */
  get retryable(): boolean {
    return this.status === 0 || this.status === 408 || this.status === 429 || this.status >= 500;
  }
}

type FetchFn = typeof fetch;

/** Client for the API's private `/internal` routes. Every request is signed with a fresh timestamp and nonce. */
export class InternalApi {
  constructor(
    private readonly baseUrl: string,
    private readonly token: string,
    private readonly hmacKey: string,
    private readonly fetchImpl: FetchFn = fetch,
    private readonly clock: () => number = Date.now,
  ) {}

  private headers(method: string, path: string, signed: Buffer | string): Record<string, string> {
    const ts = nowSeconds(this.clock);
    const nonce = newNonce();
    return {
      "x-junin-service-token": this.token,
      "x-junin-timestamp": ts,
      "x-junin-nonce": nonce,
      "x-junin-signature": sign(this.hmacKey, ts, nonce, method, path, signed),
    };
  }

  private async send<T>(method: "GET" | "POST", path: string, payload?: unknown): Promise<T | null> {
    const body = payload === undefined ? "" : JSON.stringify(payload);
    let resp: Response;
    try {
      resp = await this.fetchImpl(this.baseUrl + path, {
        method,
        headers: { ...this.headers(method, path, body), ...(payload === undefined ? {} : { "content-type": "application/json" }) },
        body: payload === undefined ? undefined : body,
        signal: AbortSignal.timeout(20_000),
      });
    } catch {
      throw new ApiError(0, "network_unavailable");
    }
    return this.parse<T>(resp);
  }

  private async parse<T>(resp: Response): Promise<T | null> {
    if (resp.status === 204) return null;
    const data: unknown = await resp.json().catch(() => null);
    if (!resp.ok) {
      const code = data && typeof data === "object" && "code" in data && typeof data.code === "string" ? data.code : "http_error";
      throw new ApiError(resp.status, code);
    }
    return data as T;
  }

  async getConfig(): Promise<CollectorConfig> {
    const cfg = await this.send<CollectorConfig>("GET", "/internal/collector/config");
    if (!cfg || !Array.isArray(cfg.allowlist)) throw new ApiError(502, "invalid_config");
    return cfg;
  }

  async heartbeat(hb: Heartbeat): Promise<{ desired_state: DesiredState }> {
    const out = await this.send<{ desired_state: DesiredState }>("POST", "/internal/collector/heartbeat", hb);
    return out ?? { desired_state: "stopped" };
  }

  async postQr(connectionId: string, qr: string | null): Promise<void> {
    await this.send("POST", "/internal/collector/qr", { connection_id: connectionId, qr });
  }

  async postChats(connectionId: string, chats: ChatEntry[]): Promise<void> {
    await this.send("POST", "/internal/collector/chats", { connection_id: connectionId, chats });
  }

  async ingest(envelopes: Envelope[]): Promise<IngestResult[]> {
    const out = await this.send<{ results: IngestResult[] }>("POST", "/internal/ingest/messages", { envelopes });
    return out?.results ?? [];
  }

  async uploadAudio(connectionId: string, externalId: string, durationS: number | null, mimetype: string, data: Buffer): Promise<void> {
    const path = "/internal/ingest/media";
    const form = new FormData();
    form.set("connection_id", connectionId);
    form.set("external_id", externalId);
    if (durationS !== null) form.set("duration_s", String(durationS));
    form.set("file", new Blob([new Uint8Array(data)], { type: mimetype }), "audio");
    let resp: Response;
    try {
      resp = await this.fetchImpl(this.baseUrl + path, {
        method: "POST",
        headers: this.headers("POST", path, mediaDigestBody(connectionId, externalId, durationS, data)),
        body: form,
        signal: AbortSignal.timeout(60_000),
      });
    } catch {
      throw new ApiError(0, "network_unavailable");
    }
    await this.parse(resp);
  }
}
