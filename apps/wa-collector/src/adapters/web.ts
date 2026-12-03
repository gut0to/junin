/**
 * Experimental, read-only WhatsApp Web adapter (whatsapp-web.js + LocalAuth).
 * Unofficial integration: optional, off by default (WA_MODE=web), used only with a session the owner
 * links explicitly by QR. It never sends, marks as read, sets presence or touches groups.
 */
import { rm } from "node:fs/promises";
import { createRequire } from "node:module";
import { join } from "node:path";

import wweb from "whatsapp-web.js";
import type { Client as ClientType, Message } from "whatsapp-web.js";

import type { CollectorSettings } from "../config.js";
import type { AdapterEvents, ChatSummary, RawMessage, WaAdapter } from "./types.js";

const { Client, LocalAuth } = wweb;
const CLIENT_ID = "junin";
const LIB_VERSION = (createRequire(import.meta.url)("whatsapp-web.js/package.json") as { version: string }).version;

function toRaw(msg: Message): RawMessage {
  const data = (msg as unknown as { _data?: Record<string, unknown> })._data ?? {};
  const duration = Number(msg.duration);
  return {
    id: msg.id._serialized,
    chatId: msg.id.remote,
    fromMe: msg.fromMe,
    timestamp: msg.timestamp,
    type: String(msg.type),
    isStatus: msg.isStatus,
    isBroadcast: msg.broadcast,
    isViewOnce: data.isViewOnce === true,
    durationSeconds: Number.isFinite(duration) && duration > 0 ? Math.round(duration) : null,
    readBody: () => msg.body ?? "",
    readChatName: async () => (await msg.getChat())?.name ?? "",
    readQuotedId: async () => (msg.hasQuotedMsg ? ((await msg.getQuotedMessage())?.id._serialized ?? null) : null),
    downloadAudio: async (maxBytes) => {
      const declared = Number(data.size);
      if (Number.isFinite(declared) && declared > maxBytes) return null; // do not download what will be refused
      const media = await msg.downloadMedia();
      if (!media) return null;
      return { mimetype: media.mimetype, data: Buffer.from(media.data, "base64") };
    },
  };
}

export class WebAdapter implements WaAdapter {
  readonly version = `whatsapp-web.js@${LIB_VERSION}`;
  private client: ClientType | null = null;

  constructor(private readonly settings: CollectorSettings) {}

  private build(): ClientType {
    const args = ["--disable-dev-shm-usage", "--disable-gpu", "--no-first-run", "--no-default-browser-check"];
    if (this.settings.chromiumNoSandbox) args.push("--no-sandbox");
    return new Client({
      authStrategy: new LocalAuth({ clientId: CLIENT_ID, dataPath: this.settings.sessionDir }),
      webVersionCache: { type: "local", path: join(this.settings.sessionDir, "web-cache") },
      takeoverOnConflict: false,
      // Listing every chat of a large account right after login can exceed puppeteer's 180s default.
      puppeteer: { headless: true, executablePath: this.settings.chromiumPath, args, protocolTimeout: 600_000 },
    });
  }

  async start(events: AdapterEvents): Promise<void> {
    // Chromium refuses to open a profile whose lock names another host. A recreated container leaves
    // exactly that behind in the session volume; this process is the profile's only user, so clear it.
    const profile = join(this.settings.sessionDir, `session-${CLIENT_ID}`);
    await Promise.all(["SingletonLock", "SingletonSocket", "SingletonCookie"].map((f) => rm(join(profile, f), { force: true })));
    const client = this.build();
    this.client = client;
    client.on("qr", (qr: string) => events.onQr(qr));
    client.on("authenticated", () => events.onStatus("connecting"));
    client.on("ready", () => events.onStatus("ready"));
    client.on("auth_failure", () => events.onStatus("error", { errorCode: "auth_failure" }));
    client.on("disconnected", (reason: unknown) => {
      const r = String(reason);
      events.onStatus("disconnected", { errorCode: r === "LOGOUT" ? "logged_out" : "connection_lost", loggedOut: r === "LOGOUT" });
    });
    client.on("change_state", (state: unknown) => {
      const s = String(state);
      if (s === "CONFLICT" || s === "TIMEOUT") events.onStatus("degraded", { errorCode: `state_${s.toLowerCase()}` });
      if (s === "CONNECTED") events.onStatus("ready");
    });
    // `message_create` covers received and sent messages; the collector dedupes by id.
    client.on("message_create", (msg: Message) => events.onMessage(toRaw(msg)));
    await client.initialize();
  }

  async stop(): Promise<void> {
    const c = this.client;
    this.client = null;
    if (c) await c.destroy();
  }

  async logout(): Promise<void> {
    const c = this.client;
    this.client = null;
    if (c) {
      try {
        await c.logout(); // unlinks the device; LocalAuth removes its session folder
      } finally {
        await c.destroy().catch(() => undefined);
      }
    }
    // Also covers logout while not running: the stored session must not survive.
    await rm(join(this.settings.sessionDir, `session-${CLIENT_ID}`), { recursive: true, force: true });
  }

  async listChats(limit: number): Promise<ChatSummary[]> {
    const c = this.client;
    if (!c) return [];
    const chats = await c.getChats();
    const direct = chats
      .filter((ch) => !ch.isGroup && (ch.id._serialized.endsWith("@c.us") || ch.id._serialized.endsWith("@lid")))
      .sort((a, b) => (b.timestamp ?? 0) - (a.timestamp ?? 0))
      .slice(0, limit);
    const out: ChatSummary[] = [];
    for (const ch of direct) {
      const refs = await this.resolveRefs(ch.id._serialized).catch(() => [ch.id._serialized]);
      // Only the chat's name and recency are read; `lastMessage` is deliberately left alone.
      out.push({ ref: refs[0] ?? ch.id._serialized, name: (ch.name || "").slice(0, 120), lastAt: ch.timestamp || null });
    }
    return out;
  }

  async recentMessages(sinceEpochSec: number, chatLimit: number, perChat: number): Promise<RawMessage[]> {
    const c = this.client;
    if (!c) return [];
    // `getChats()` serializes every chat of the account and times out on large ones; read only the ids
    // and last-activity times of chats in the page, then open just the recent direct ones.
    const page = (c as unknown as { pupPage?: { evaluate: <T>(fn: (since: number) => T, since: number) => Promise<T> } }).pupPage;
    if (!page) return [];
    const ids = await page.evaluate((since: number) => {
      type ChatCollection = { getModelsArray: () => Array<{ id: { _serialized: string }; t?: number }> };
      const g = globalThis as unknown as { Store?: { Chat?: ChatCollection }; require?: (m: string) => { Chat?: ChatCollection } };
      const chats = g.Store?.Chat ?? g.require?.("WAWebCollections")?.Chat;
      if (!chats) throw new Error("chat_store_unavailable");
      return chats.getModelsArray()
        .filter((ch) => (ch.t ?? 0) >= since)
        .sort((a, b) => (b.t ?? 0) - (a.t ?? 0))
        .map((ch) => ch.id._serialized);
    }, sinceEpochSec);
    const direct = ids.filter((id) => id.endsWith("@c.us") || id.endsWith("@lid")).slice(0, chatLimit);
    const out: RawMessage[] = [];
    for (const id of direct) {
      const ch = await c.getChatById(id).catch(() => null);
      if (!ch) continue;
      const msgs = await ch.fetchMessages({ limit: perChat }).catch(() => [] as Message[]);
      for (const m of msgs) if (m.timestamp >= sinceEpochSec) out.push(toRaw(m));
    }
    return out.sort((a, b) => a.timestamp - b.timestamp);
  }

  async resolveRefs(chatId: string): Promise<string[]> {
    if (chatId.endsWith("@c.us")) return [chatId];
    if (!chatId.endsWith("@lid") || !this.client) return [chatId];
    // Newer WhatsApp versions address chats by LID; map back to the phone form the owner authorized.
    const pairs = await this.client.getContactLidAndPhone([chatId]);
    const pn = pairs[0]?.pn;
    const phone = pn ? (pn.includes("@") ? pn.replace(/@s\.whatsapp\.net$/, "@c.us") : `${pn}@c.us`) : null;
    return phone ? [phone, chatId] : [chatId];
  }
}
