import { mkdtemp, readFile, readdir, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";

import { afterEach, beforeEach, describe, expect, it } from "vitest";

import type { Envelope } from "../src/api.js";
import { Spool, deriveSpoolKey } from "../src/spool.js";
import { ALLOWED, AUDIO_OK, CONN } from "./helpers.js";

const env = (id: string, ref = ALLOWED): Envelope => ({
  schema_version: "1.0",
  source: "whatsapp_web",
  connection_id: CONN,
  external_id: id,
  contact_external_ref: ref,
  chat_kind: "direct",
  direction: "incoming",
  occurred_at: "2026-12-03T12:00:00.000Z",
  kind: "text",
  body: "conteúdo sigiloso fictício",
});

let dir: string;
let now = 1_000_000;
const key = deriveSpoolKey("chave-hmac-ficticia-0123456789abcdef");
const make = (max = 10, ttl = 60_000) => new Spool(dir, key, max, ttl, () => now);

beforeEach(async () => {
  dir = await mkdtemp(join(tmpdir(), "junin-spool-"));
  now = 1_000_000;
});
afterEach(async () => {
  await rm(dir, { recursive: true, force: true });
});

describe("Spool", () => {
  it("stores items encrypted, without ids or content in file names", async () => {
    const s = make();
    await s.init();
    await s.put(ALLOWED, env("ID-SECRETO"));
    const [file] = await readdir(dir);
    expect(file).toMatch(/^\d{15}-\d{6}-[0-9a-f]{8}\.spool$/);
    const raw = await readFile(join(dir, file ?? ""));
    expect(raw.toString("latin1")).not.toContain("sigiloso");
    expect(raw.toString("latin1")).not.toContain("ID-SECRETO");
    const { items } = await s.take(10);
    expect(items[0]?.item.envelope.body).toBe("conteúdo sigiloso fictício");
  });

  it("keeps order and drops the oldest when full", async () => {
    const s = make(3);
    await s.init();
    let dropped = 0;
    for (let i = 0; i < 5; i++) {
      now++;
      dropped += await s.put(ALLOWED, env(`m${i}`));
    }
    expect(dropped).toBe(2);
    const { items } = await s.take(10);
    expect(items.map((i) => i.item.envelope.external_id)).toEqual(["m2", "m3", "m4"]);
  });

  it("expires old items and refuses items encrypted with another key", async () => {
    const s = make(10, 1000);
    await s.init();
    await s.put(ALLOWED, env("old"));
    now += 5000;
    await s.put(ALLOWED, env("new"));
    const other = new Spool(dir, deriveSpoolKey("outra-chave-ficticia-0123456789abcdef"), 10, 1000, () => now);
    await other.put(ALLOWED, env("foreign"));
    const { items, expired } = await s.take(10);
    expect(items.map((i) => i.item.envelope.external_id)).toEqual(["new"]);
    expect(expired).toBe(2);
  });

  it("purges revoked contacts and clears everything on logout", async () => {
    const s = make();
    await s.init();
    await s.put(ALLOWED, env("a"));
    await s.put(AUDIO_OK, env("b", AUDIO_OK));
    expect(await s.purge((ref) => ref === AUDIO_OK)).toBe(1);
    expect(await s.count()).toBe(1);
    await s.clear();
    expect(await s.count()).toBe(0);
  });
});
