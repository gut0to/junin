import { mkdtemp, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";

import { afterEach, beforeEach, describe, expect, it } from "vitest";

import { ApiError } from "../src/api.js";
import { Collector } from "../src/collector.js";
import { Spool, deriveSpoolKey } from "../src/spool.js";
import { AUDIO_OK, FakeAdapter, FakeApi, MemoryLog, cfg, msg } from "./helpers.js";

let dir: string;
let now: number;
let timers: Array<{ fn: () => void; ms: number }>;
let api: FakeApi;
let adapters: FakeAdapter[];
let log: MemoryLog;
let spool: Spool;

function collector(maxReconnects = 2): Collector {
  return new Collector({
    api,
    createAdapter: () => {
      const a = new FakeAdapter();
      adapters.push(a);
      return a;
    },
    spool,
    log,
    options: { pollMs: 15_000, configMaxAgeMs: 90_000, maxReconnects, reconnectBaseMs: 1000 },
    clock: () => now,
    setTimer: (fn, ms) => timers.push({ fn, ms }),
  });
}
const adapter = () => adapters[adapters.length - 1]!;
const settle = () => new Promise<void>((r) => setImmediate(r));
const lastHb = () => api.heartbeats[api.heartbeats.length - 1]!;

beforeEach(async () => {
  dir = await mkdtemp(join(tmpdir(), "junin-collector-"));
  now = Date.UTC(2026, 11, 3, 12);
  timers = [];
  api = new FakeApi();
  adapters = [];
  log = new MemoryLog();
  spool = new Spool(dir, deriveSpoolKey("chave-hmac-ficticia-0123456789abcdef"), 100, 3_600_000, () => now);
  await spool.init();
});
afterEach(async () => {
  await rm(dir, { recursive: true, force: true });
});

describe("Collector", () => {
  it("stays stopped until the owner links and starts it", async () => {
    api.config = cfg({ connection_id: null, desired_state: "stopped", allowlist: [] });
    const c = collector();
    await c.tick();
    expect(adapters).toHaveLength(0);
    expect(api.heartbeats).toHaveLength(0);
    api.config = cfg({ desired_state: "stopped" });
    await c.tick();
    expect(adapters).toHaveLength(0);
    expect(lastHb().status).toBe("disabled");
  });

  it("starts, forwards the QR without logging it, and reports ready", async () => {
    const c = collector();
    await c.tick();
    expect(adapter().started).toBe(1);
    adapter().events!.onQr("2@QR-FICTICIO-NAO-LOGAR");
    expect(api.qrs).toEqual(["2@QR-FICTICIO-NAO-LOGAR"]);
    await c.tick();
    expect(lastHb().status).toBe("awaiting_qr");
    adapter().events!.onStatus("ready");
    await c.tick();
    expect(lastHb()).toMatchObject({ status: "ready", adapter_version: "fake@1" });
    expect(log.lines.join("\n")).not.toContain("QR-FICTICIO");
  });

  it("sends the chat list only while the owner asks for it, at most once a minute", async () => {
    const c = collector();
    await c.tick();
    adapter().chats = [{ ref: "5511900000009@c.us", name: "Cliente Fictício", lastAt: 1_764_720_000 }];
    adapter().events!.onStatus("ready");
    await c.tick();
    expect(adapter().listCalls).toBe(0); // not requested
    api.config = cfg({ list_chats: true });
    await c.tick();
    expect(api.chatLists).toEqual([[{ ref: "5511900000009@c.us", name: "Cliente Fictício", last_at: "2025-12-03T00:00:00.000Z" }]]);
    await c.tick();
    expect(api.chatLists).toHaveLength(1);
    now += 61_000;
    await c.tick();
    expect(api.chatLists).toHaveLength(2);
    expect(log.lines.join("\n")).not.toContain("Cliente Fictício");
  });

  it("ingests only allowed direct messages, deduped, and never logs content", async () => {
    const c = collector();
    await c.tick();
    const ok = msg();
    const ev = adapter().events!;
    ev.onMessage(ok);
    ev.onMessage(ok); // duplicate event
    ev.onMessage(msg({ chatId: "120363000000000000@g.us", body: "grupo sigiloso" }));
    ev.onMessage(msg({ chatId: "5511999999999@c.us", body: "não autorizado" }));
    await c.drain();
    expect(api.ingested.map((e) => e.external_id)).toEqual([ok.id]);
    expect(log.lines.join("\n")).not.toMatch(/parcela|sigiloso|autorizado|5511/);
  });

  it("on ready, re-reads recent history so messages from while it was down still arrive", async () => {
    const c = collector();
    await c.tick();
    const missed = msg({ timestamp: Math.floor(now / 1000) - 3600 });
    const tooOld = msg({ timestamp: Math.floor(now / 1000) - 3 * 86_400 });
    const live = msg();
    adapter().history = [tooOld, missed, live];
    const ev = adapter().events!;
    ev.onMessage(live); // already seen live: not sent twice
    ev.onStatus("ready");
    await settle();
    const later = timers.find((t) => t.ms === 60_000)!;
    later.fn();
    await c.drain();
    expect(api.ingested.map((e) => e.external_id).sort()).toEqual([live.id, missed.id].sort());
  });

  it("an unhandled browser error restarts the adapter instead of the process", async () => {
    const c = collector();
    await c.tick();
    adapter().events!.onStatus("ready");
    await settle();
    await c.adapterCrashed();
    expect(lastHb().status).toBe("disconnected");
    const reconnect = timers.find((t) => t.ms === 1000)!;
    reconnect.fn();
    await settle();
    expect(adapters).toHaveLength(2);
  });

  it("fails closed when the allowlist cannot be refreshed and reports the gap", async () => {
    const c = collector();
    await c.tick();
    adapter().events!.onStatus("ready");
    api.configError = new ApiError(0, "network_unavailable");
    now += 120_000; // older than configMaxAgeMs
    await c.tick();
    const m = msg();
    adapter().events!.onMessage(m);
    await c.drain();
    expect(api.ingested).toHaveLength(0);
    expect(m.bodyReads).toBe(0);
    expect(lastHb()).toMatchObject({ status: "degraded", gap_ended_at: null });
    expect(lastHb().gap_started_at).toBeTruthy();
    api.configError = null;
    now += 1000;
    await c.tick();
    expect(lastHb().status).toBe("ready");
    expect(lastHb().gap_ended_at).toBeTruthy();
  });

  it("spools while the API is down and flushes once it is back", async () => {
    const c = collector();
    await c.tick();
    api.down = true;
    adapter().events!.onMessage(msg());
    adapter().events!.onMessage(msg());
    await c.drain();
    expect(await spool.count()).toBe(2);
    api.down = false;
    await c.tick();
    expect(await spool.count()).toBe(0);
    expect(api.ingested).toHaveLength(2);
  });

  it("revoking a contact purges its spooled messages", async () => {
    const c = collector();
    await c.tick();
    api.down = true;
    adapter().events!.onMessage(msg());
    await c.drain();
    api.down = false;
    api.config = cfg({ allowlist: [{ ref: AUDIO_OK, audio: true }] });
    await c.tick();
    expect(await spool.count()).toBe(0);
    expect(api.ingested).toHaveLength(0);
  });

  it("uploads audio only for opted-in contacts and within limits", async () => {
    const c = collector();
    await c.tick();
    const ev = adapter().events!;
    ev.onMessage(msg({ type: "ptt" })); // contact without audio opt-in
    ev.onMessage(msg({ type: "ptt", chatId: AUDIO_OK, durationSeconds: 12 }));
    ev.onMessage(msg({ type: "ptt", chatId: AUDIO_OK, durationSeconds: 3600 })); // too long
    ev.onMessage(msg({ type: "ptt", chatId: AUDIO_OK, downloadAudio: () => Promise.resolve({ mimetype: "audio/ogg", data: Buffer.alloc(2048) }) })); // too large
    ev.onMessage(msg({ type: "ptt", chatId: AUDIO_OK, downloadAudio: () => Promise.resolve({ mimetype: "text/html", data: Buffer.from("x") }) }));
    await c.drain();
    expect(api.ingested).toHaveLength(5);
    expect(api.audio).toEqual([{ externalId: api.ingested[1]!.external_id, mime: "audio/ogg", size: 13 }]);
  });

  it("reconnects with bounded backoff and then waits for the owner", async () => {
    const c = collector(2);
    await c.tick();
    adapter().events!.onStatus("disconnected", { errorCode: "connection_lost" });
    await settle();
    expect(timers.map((t) => t.ms)).toEqual([1000]);
    timers.shift()!.fn();
    expect(adapters).toHaveLength(2);
    adapter().events!.onStatus("disconnected");
    await settle();
    expect(timers.map((t) => t.ms)).toEqual([2000]);
    timers.shift()!.fn();
    adapter().events!.onStatus("disconnected");
    await settle();
    await c.tick();
    expect(adapters).toHaveLength(3); // no further restart
    expect(lastHb()).toMatchObject({ status: "error", error_code: "reconnect_exhausted" });
    api.config = cfg({ desired_state: "stopped" });
    await c.tick();
    api.config = cfg();
    await c.tick();
    expect(adapters).toHaveLength(4); // owner stopped and started again
  });

  it("does not retry after an auth failure or an unlink from the phone", async () => {
    const c = collector();
    await c.tick();
    adapter().events!.onStatus("error", { errorCode: "auth_failure" });
    await c.tick();
    await c.tick();
    expect(adapters).toHaveLength(1);
    expect(timers).toHaveLength(0);
    expect(lastHb()).toMatchObject({ status: "error", error_code: "auth_failure" });
  });

  it("logout unlinks, deletes the spool and tells the API", async () => {
    const c = collector();
    await c.tick();
    api.down = true;
    adapter().events!.onMessage(msg());
    await c.drain();
    api.down = false;
    api.config.desired_state = "logout";
    await c.tick();
    expect(adapter().loggedOut).toBe(1);
    expect(await spool.count()).toBe(0);
    expect(lastHb()).toMatchObject({ logged_out: true, status: "disabled" });
    expect(api.config.desired_state).toBe("stopped");
  });

  it("ignores events from an adapter that was already replaced", async () => {
    const c = collector();
    await c.tick();
    const old = adapter();
    api.config = cfg({ desired_state: "stopped" });
    await c.tick();
    old.events!.onMessage(msg());
    await c.drain();
    expect(api.ingested).toHaveLength(0);
    expect(old.stopped).toBe(1);
  });
});
