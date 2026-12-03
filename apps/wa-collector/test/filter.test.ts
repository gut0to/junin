import { describe, expect, it, vi } from "vitest";

import { Allowlist, MAX_BODY, buildEnvelope, chatKind, decide } from "../src/filter.js";
import { ALLOWED, AUDIO_OK, CONN, msg } from "./helpers.js";

const allow = new Allowlist([
  { ref: ALLOWED, audio: false },
  { ref: AUDIO_OK, audio: true },
]);
const same = (id: string) => Promise.resolve([id]);

describe("chatKind", () => {
  it.each([
    ["5511900000001@c.us", "direct"],
    ["123456789012345@lid", "direct"],
    ["120363000000000000@g.us", "group"],
    ["status@broadcast", "status"],
    ["1234@broadcast", "broadcast"],
    ["1203630000@newsletter", "newsletter"],
    ["abc@c.us", "unknown"],
    ["5511900000001@s.whatsapp.net", "unknown"],
    ["", "unknown"],
  ])("%s → %s", (id, kind) => {
    expect(chatKind(id)).toBe(kind);
  });
});

describe("decide", () => {
  it("accepts an allowed direct text", async () => {
    await expect(decide(msg(), allow, same)).resolves.toEqual({ accept: true, ref: ALLOWED, kind: "text", audio: false });
  });

  it("drops groups, status, broadcast and newsletters before resolving or reading anything", async () => {
    const resolve = vi.fn(same);
    for (const m of [
      msg({ chatId: "120363000000000000@g.us" }),
      msg({ chatId: "status@broadcast", isStatus: true }),
      msg({ isBroadcast: true }),
      msg({ chatId: "1203630000@newsletter" }),
    ]) {
      const d = await decide(m, allow, resolve);
      expect(d.accept).toBe(false);
      expect(m.bodyReads).toBe(0);
    }
    expect(resolve).not.toHaveBeenCalled();
  });

  it("drops contacts that are not in the allowlist and unknown types", async () => {
    await expect(decide(msg({ chatId: "5511999999999@c.us" }), allow, same)).resolves.toEqual({ accept: false, reason: "contact_not_allowed" });
    await expect(decide(msg({ type: "e2e_notification" }), allow, same)).resolves.toEqual({ accept: false, reason: "unsupported_type" });
    await expect(decide(msg({ type: "revoked" }), allow, same)).resolves.toEqual({ accept: false, reason: "unsupported_type" });
  });

  it("fails closed with an empty allowlist or a resolver error", async () => {
    await expect(decide(msg(), new Allowlist([]), same)).resolves.toEqual({ accept: false, reason: "contact_not_allowed" });
    await expect(decide(msg(), allow, () => Promise.reject(new Error("x")))).resolves.toEqual({ accept: false, reason: "ref_unresolved" });
  });

  it("matches a LID chat through the phone form the owner authorized", async () => {
    const lid = "123456789012345@lid";
    const d = await decide(msg({ chatId: lid }), allow, (id) => Promise.resolve(id === lid ? [ALLOWED, lid] : [id]));
    expect(d).toEqual({ accept: true, ref: ALLOWED, kind: "text", audio: false });
  });

  it("monitors every direct chat when the owner chose it, but never groups or blocked contacts", async () => {
    const other = "5511999999999@c.us";
    const blockedLid = "999999999999999@lid";
    const all = new Allowlist([], true, ["5511888888888@c.us"]);
    await expect(decide(msg({ chatId: other }), all, same)).resolves.toEqual({ accept: true, ref: other, kind: "text", audio: false });
    await expect(decide(msg({ chatId: "5511888888888@c.us" }), all, same)).resolves.toEqual({ accept: false, reason: "contact_not_allowed" });
    // A LID chat whose phone form was blocked stays out too.
    const viaLid = (id: string) => Promise.resolve(id === blockedLid ? ["5511888888888@c.us", blockedLid] : [id]);
    await expect(decide(msg({ chatId: blockedLid }), all, viaLid)).resolves.toEqual({ accept: false, reason: "contact_not_allowed" });
    const group = msg({ chatId: "120363000000000000@g.us" });
    await expect(decide(group, all, same)).resolves.toEqual({ accept: false, reason: "not_direct_chat" });
    expect(group.bodyReads).toBe(0);
    // Audio still needs the per-contact opt-in.
    await expect(decide(msg({ type: "ptt", chatId: other }), all, same)).resolves.toMatchObject({ accept: true, audio: false });
    expect(all.has(other) && !all.has("5511888888888@c.us")).toBe(true);
  });

  it("allows audio download only with per-contact opt-in and never for view-once", async () => {
    await expect(decide(msg({ type: "ptt" }), allow, same)).resolves.toMatchObject({ kind: "audio", audio: false });
    await expect(decide(msg({ type: "ptt", chatId: AUDIO_OK }), allow, same)).resolves.toMatchObject({ kind: "audio", audio: true });
    await expect(decide(msg({ type: "ptt", chatId: AUDIO_OK, isViewOnce: true }), allow, same)).resolves.toMatchObject({ audio: false });
  });
});

describe("buildEnvelope", () => {
  it("builds a schema 1.0 envelope with UTC time and direction", async () => {
    const m = msg({ fromMe: true, readQuotedId: () => Promise.resolve("true_x_Q1") });
    const env = await buildEnvelope(m, { accept: true, ref: ALLOWED, kind: "text", audio: false }, CONN);
    expect(env).toEqual({
      schema_version: "1.0",
      source: "whatsapp_web",
      connection_id: CONN,
      external_id: m.id,
      contact_external_ref: ALLOWED,
      chat_kind: "direct",
      direction: "outgoing",
      occurred_at: "2025-12-03T00:00:00.000Z",
      kind: "text",
      body: "Olá, tudo certo com a parcela A?",
      reply_to_external_id: "true_x_Q1",
      media_ref: null,
      contact_name: "Contato Fictício",
    });
  });

  it("never extracts content from attachments and truncates long text", async () => {
    const img = msg({ type: "image", body: "legenda" });
    const env = await buildEnvelope(img, { accept: true, ref: ALLOWED, kind: "image", audio: false }, CONN);
    expect(env.body).toBeNull();
    expect(img.bodyReads).toBe(0);
    const long = await buildEnvelope(msg({ body: "a".repeat(MAX_BODY + 50) }), { accept: true, ref: ALLOWED, kind: "text", audio: false }, CONN);
    expect(long.body).toHaveLength(MAX_BODY);
  });
});
