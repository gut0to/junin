import { ApiError, type CollectorConfig, type ConnStatus, type Envelope, type InternalApi } from "./api.js";
import type { AdapterEvents, RawMessage, StatusInfo, WaAdapter } from "./adapters/types.js";
import { Allowlist, buildEnvelope, chatKind, decide } from "./filter.js";
import type { Logger } from "./log.js";
import type { Spool } from "./spool.js";

export type CollectorApi = Pick<InternalApi, "getConfig" | "heartbeat" | "postQr" | "ingest" | "uploadAudio" | "postChats">;

export interface CollectorOptions {
  pollMs: number;
  configMaxAgeMs: number;
  maxReconnects: number;
  /** Base delay for reconnect backoff (doubles per attempt, capped at 5 min). */
  reconnectBaseMs?: number;
  /** How far back to re-read direct chats when the connection becomes ready (default 24h). */
  backfillMs?: number;
  /** Wait after ready before the backfill starts (default 60s). */
  backfillDelayMs?: number;
}

export interface CollectorDeps {
  api: CollectorApi;
  createAdapter: () => WaAdapter;
  spool: Spool;
  log: Logger;
  options: CollectorOptions;
  clock?: () => number;
  setTimer?: (fn: () => void, ms: number) => void;
}

const AUDIO_MIME = /^audio\/(ogg|opus|mpeg|mp4|aac|wav|x-wav|webm)\b/;
const SEEN_MAX = 5000;
const SPOOL_BATCH = 50;
const CHAT_LIST_LIMIT = 100;
const CHAT_LIST_EVERY_MS = 60_000;

function errorCodeOf(e: unknown): string {
  return e instanceof ApiError ? e.code : "unexpected_error";
}

export class Collector {
  private config: CollectorConfig | null = null;
  private configAt = 0;
  private allow = new Allowlist([]);
  private adapter: WaAdapter | null = null;
  private adapterVersion: string | null = null;
  private status: ConnStatus = "disabled";
  private errorCode: string | null = null;
  private gapStart: string | null = null;
  private gapEnd: string | null = null;
  private loggedOut = false;
  private reconnects = 0;
  /** Set after auth failure, unlink on the phone or exhausted reconnects: waits for the owner (stop/start or relink). */
  private blocked = false;
  private reconnectPending = false;
  private chatsSentAt = 0;
  private readonly seen = new Set<string>();
  private queue: Promise<void> = Promise.resolve();
  private running = false;
  private readonly clock: () => number;
  private readonly setTimer: (fn: () => void, ms: number) => void;

  constructor(private readonly deps: CollectorDeps) {
    this.clock = deps.clock ?? Date.now;
    // Not unref'd: while idle (WhatsApp off) the poll timer is the only thing keeping the process alive.
    this.setTimer = deps.setTimer ?? ((fn, ms) => void setTimeout(fn, ms));
  }

  private get connectionId(): string | null {
    return this.config?.connection_id ?? null;
  }

  /** The allowlist is trusted only while fresh; otherwise the collector fails closed. */
  allowlistValid(): boolean {
    return this.config !== null && this.clock() - this.configAt <= this.deps.options.configMaxAgeMs;
  }

  get currentStatus(): ConnStatus {
    return this.status === "ready" && !this.allowlistValid() ? "degraded" : this.status;
  }

  private markGap(reason: string): void {
    if (!this.gapStart || this.gapEnd) {
      this.gapStart = new Date(this.clock()).toISOString();
      this.gapEnd = null;
      this.deps.log.log("warn", "collection_gap_started", { reason });
    }
  }

  // ------------------------------------------------------------------ loop

  async tick(): Promise<void> {
    try {
      await this.applyConfig(await this.deps.api.getConfig());
    } catch (e) {
      this.deps.log.log("warn", "config_unavailable", { code: errorCodeOf(e) });
      if (!this.allowlistValid() && this.adapter) this.markGap("allowlist_stale");
    }
    await this.reconcile();
    await this.sendChatList();
    await this.flushSpool();
    await this.sendHeartbeat();
  }

  async run(): Promise<void> {
    this.running = true;
    while (this.running) {
      await this.tick();
      await new Promise<void>((r) => this.setTimer(r, this.deps.options.pollMs));
    }
  }

  async shutdown(): Promise<void> {
    this.running = false;
    await this.queue.catch(() => undefined);
    if (this.adapter) {
      await this.stopAdapter();
      this.status = "disconnected";
      this.errorCode = "collector_stopped";
      await this.sendHeartbeat();
    }
  }

  private async applyConfig(cfg: CollectorConfig): Promise<void> {
    const previous = this.connectionId;
    if (previous && cfg.connection_id !== previous && this.adapter) {
      await this.stopAdapter(); // workspace link changed: never keep collecting for an old link
    }
    this.config = cfg;
    this.configAt = this.clock();
    this.allow = new Allowlist(cfg.allowlist, cfg.monitor_all_direct === true, cfg.blocklist ?? []);
    if (cfg.desired_state === "stopped") {
      this.blocked = false;
      this.reconnects = 0;
    }
    const purged = await this.deps.spool.purge((ref) => this.allow.has(ref));
    if (purged) this.deps.log.log("info", "spool_purged_revoked", { count: purged });
  }

  private async reconcile(): Promise<void> {
    const desired = this.connectionId ? this.config?.desired_state : "stopped";
    if (desired === "logout") {
      await this.logout();
      return;
    }
    if (desired === "running") {
      if (!this.adapter && !this.blocked && !this.reconnectPending) await this.startAdapter();
      return;
    }
    if (this.adapter) await this.stopAdapter();
    this.status = "disabled";
    this.errorCode = null;
  }

  /** Only while the owner has the picker open, and at most once a minute. */
  private async sendChatList(): Promise<void> {
    const connId = this.connectionId;
    if (!connId || !this.config?.list_chats || !this.adapter || this.status !== "ready") return;
    if (this.chatsSentAt && this.clock() - this.chatsSentAt < CHAT_LIST_EVERY_MS) return;
    this.chatsSentAt = this.clock();
    try {
      const chats = await this.adapter.listChats(CHAT_LIST_LIMIT);
      await this.deps.api.postChats(
        connId,
        chats.map((c) => ({ ref: c.ref, name: c.name, last_at: c.lastAt ? new Date(c.lastAt * 1000).toISOString() : null })),
      );
      this.deps.log.log("info", "chat_list_sent", { count: chats.length });
    } catch (e) {
      this.deps.log.log("warn", "chat_list_failed", { code: errorCodeOf(e) });
    }
  }

  // ------------------------------------------------------------------ adapter lifecycle

  private events(adapter: WaAdapter): AdapterEvents {
    const current = () => this.adapter === adapter;
    return {
      onMessage: (m) => {
        if (!current()) return;
        this.queue = this.queue.then(() => this.handle(m, adapter)).catch((e: unknown) => this.deps.log.log("error", "message_handling_failed", { code: errorCodeOf(e) }));
      },
      onStatus: (s, info) => {
        if (current()) void this.onStatus(s, info);
      },
      onQr: (qr) => {
        if (!current() || !this.connectionId) return;
        this.status = "awaiting_qr";
        this.deps.api.postQr(this.connectionId, qr).catch((e: unknown) => this.deps.log.log("warn", "qr_post_failed", { code: errorCodeOf(e) }));
      },
    };
  }

  private async startAdapter(): Promise<void> {
    const adapter = this.deps.createAdapter();
    this.adapter = adapter;
    this.adapterVersion = adapter.version;
    this.status = "connecting";
    this.errorCode = null;
    this.deps.log.log("info", "adapter_starting", { version: adapter.version });
    try {
      await adapter.start(this.events(adapter));
    } catch (e) {
      // The message helps tell a stale browser profile from a missing binary; it never carries message content.
      this.deps.log.log("error", "adapter_start_failed", { code: e instanceof Error ? e.name : "unknown", detail: e instanceof Error ? e.message.slice(0, 200) : undefined });
      await this.onStatus("disconnected", { errorCode: "start_failed" });
    }
  }

  private async stopAdapter(): Promise<void> {
    const a = this.adapter;
    this.adapter = null;
    if (a) await a.stop().catch(() => undefined);
  }

  private async logout(): Promise<void> {
    const a = this.adapter ?? this.deps.createAdapter();
    this.adapter = null;
    try {
      await a.logout();
    } catch (e) {
      this.deps.log.log("warn", "logout_failed", { code: e instanceof Error ? e.name : "unknown" });
    }
    await this.deps.spool.clear();
    this.loggedOut = true;
    this.blocked = false;
    this.status = "disabled";
    this.errorCode = null;
    this.deps.log.log("info", "logged_out");
  }

  private async onStatus(s: ConnStatus, info: StatusInfo = {}): Promise<void> {
    this.status = s;
    this.errorCode = info.errorCode ?? null;
    if (s === "ready") {
      this.reconnects = 0;
      const a = this.adapter;
      // Give WhatsApp Web time to finish its initial sync before listing chats.
      if (a) this.setTimer(() => this.backfill(a, 1), this.deps.options.backfillDelayMs ?? 60_000);
    } else if (s === "error") {
      this.markGap("auth_failure");
      this.blocked = true; // needs the owner to relink; never retried in a loop
      await this.stopAdapter();
    } else if (s === "disconnected") {
      this.markGap("disconnected");
      await this.stopAdapter();
      if (info.loggedOut) {
        this.blocked = true;
        this.errorCode = "logged_out_on_phone";
      } else {
        this.scheduleReconnect();
      }
    }
    await this.sendHeartbeat();
  }

  private scheduleReconnect(): void {
    if (this.reconnects >= this.deps.options.maxReconnects) {
      this.blocked = true;
      this.status = "error";
      this.errorCode = "reconnect_exhausted";
      this.deps.log.log("error", "reconnect_exhausted", { attempts: this.reconnects });
      return;
    }
    const delay = Math.min((this.deps.options.reconnectBaseMs ?? 5000) * 2 ** this.reconnects, 300_000);
    this.reconnects++;
    this.reconnectPending = true;
    this.deps.log.log("info", "reconnect_scheduled", { attempt: this.reconnects, delay_ms: delay });
    this.setTimer(() => {
      this.reconnectPending = false;
      if (!this.adapter && !this.blocked && this.config?.desired_state === "running") void this.startAdapter();
    }, delay);
  }

  /**
   * Re-reads recent direct chats after (re)connecting, so messages that arrived while the collector was
   * down still reach the API. Already-ingested ones are deduplicated by the API (and by `seen` here).
   */
  private backfill(adapter: WaAdapter, attempt: number): void {
    if (this.adapter !== adapter) return;
    const since = Math.floor((this.clock() - (this.deps.options.backfillMs ?? 86_400_000)) / 1000);
    this.queue = this.queue
      .then(async () => {
        const msgs = await adapter.recentMessages(since, 40, 40);
        for (const m of msgs) if (this.adapter === adapter) await this.handle(m, adapter);
        this.deps.log.log("info", "backfill_done", { count: msgs.length });
      })
      .catch((e: unknown) => {
        this.deps.log.log("warn", "backfill_failed", { attempt, code: errorCodeOf(e), detail: e instanceof Error ? e.message.slice(0, 200) : undefined });
        if (attempt < 3) this.setTimer(() => this.backfill(adapter, attempt + 1), 120_000);
      });
  }

  /** The browser library failed outside any awaited call: restart the adapter instead of the process. */
  async adapterCrashed(): Promise<void> {
    if (this.adapter) await this.onStatus("disconnected", { errorCode: "adapter_crashed" });
  }

  /** Waits until queued messages are handled (tests and shutdown). */
  async drain(): Promise<void> {
    await this.queue;
  }

  // ------------------------------------------------------------------ messages

  private async handle(m: RawMessage, adapter: WaAdapter): Promise<void> {
    if (this.seen.has(m.id)) return;
    this.seen.add(m.id);
    if (this.seen.size > SEEN_MAX) this.seen.delete(this.seen.values().next().value as string);
    const connId = this.connectionId;
    if (!connId || this.config?.desired_state !== "running") return;
    if (!this.allowlistValid()) {
      this.markGap("allowlist_stale"); // fail closed: nothing is read or stored
      return;
    }
    const d = await decide(m, this.allow, (id) => adapter.resolveRefs(id));
    if (!d.accept) {
      this.deps.log.log("debug", "message_dropped", { reason: d.reason, chat: chatKind(m.chatId), type: m.type });
      return;
    }
    const env = await buildEnvelope(m, d, connId);
    let created = false;
    try {
      const [r] = await this.deps.api.ingest([env]);
      created = r?.status === "created";
      if (r?.status === "rejected") this.deps.log.log("info", "message_rejected", { code: r.code });
    } catch (e) {
      if (e instanceof ApiError && e.retryable) {
        const dropped = await this.deps.spool.put(d.ref, env);
        this.deps.log.log("warn", "message_spooled", { code: e.code });
        if (dropped) this.markGap("spool_full");
      } else {
        this.deps.log.log("warn", "message_not_ingested", { code: errorCodeOf(e) });
      }
      return;
    }
    if (created && d.audio && this.config.audio_enabled) await this.audio(m, env, connId);
  }

  private async audio(m: RawMessage, env: Envelope, connId: string): Promise<void> {
    const maxBytes = this.config?.max_media_bytes ?? 15 * 1024 * 1024;
    const maxSeconds = this.config?.max_media_seconds ?? 600;
    if (m.durationSeconds !== null && m.durationSeconds > maxSeconds) {
      this.deps.log.log("info", "audio_skipped", { reason: "too_long" });
      return;
    }
    try {
      const media = await m.downloadAudio(maxBytes);
      if (!media) return;
      const mime = media.mimetype.split(";")[0]?.trim().toLowerCase() ?? "";
      if (media.data.length > maxBytes || !AUDIO_MIME.test(mime)) {
        this.deps.log.log("info", "audio_skipped", { reason: media.data.length > maxBytes ? "too_large" : "unsupported_mime" });
        return;
      }
      await this.deps.api.uploadAudio(connId, env.external_id, m.durationSeconds, mime, media.data);
    } catch (e) {
      this.deps.log.log("warn", "audio_upload_failed", { code: errorCodeOf(e) });
    }
  }

  private async flushSpool(): Promise<void> {
    const connId = this.connectionId;
    if (!connId || !this.allowlistValid()) return;
    for (;;) {
      const { items, expired } = await this.deps.spool.take(SPOOL_BATCH);
      if (expired) this.markGap("spool_expired");
      if (!items.length) return;
      const sendable = [];
      for (const it of items) {
        if (!this.allow.has(it.item.ref) || it.item.envelope.connection_id !== connId) await this.deps.spool.remove(it.file);
        else sendable.push(it);
      }
      if (!sendable.length) continue;
      try {
        await this.deps.api.ingest(sendable.map((it) => it.item.envelope));
      } catch (e) {
        if (e instanceof ApiError && e.retryable) return; // still unavailable: keep for later
        this.deps.log.log("warn", "spool_batch_rejected", { code: errorCodeOf(e) });
      }
      for (const it of sendable) await this.deps.spool.remove(it.file); // stored, duplicate or definitively rejected
      this.deps.log.log("info", "spool_flushed", { count: sendable.length });
    }
  }

  private async sendHeartbeat(): Promise<void> {
    const connId = this.connectionId;
    if (!connId) return;
    if (this.gapStart && !this.gapEnd && this.status === "ready" && this.allowlistValid()) {
      this.gapEnd = new Date(this.clock()).toISOString();
    }
    try {
      const res = await this.deps.api.heartbeat({
        connection_id: connId,
        status: this.currentStatus,
        error_code: this.errorCode,
        adapter_version: this.adapterVersion,
        gap_started_at: this.gapStart,
        gap_ended_at: this.gapEnd,
        logged_out: this.loggedOut,
      });
      this.loggedOut = false;
      if (this.gapEnd) {
        this.gapStart = null;
        this.gapEnd = null;
      }
      if (this.config && res.desired_state !== this.config.desired_state) {
        this.config = { ...this.config, desired_state: res.desired_state };
      }
    } catch (e) {
      this.deps.log.log("warn", "heartbeat_failed", { code: errorCodeOf(e) });
    }
  }
}
