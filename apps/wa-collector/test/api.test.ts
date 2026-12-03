import { describe, expect, it, vi } from "vitest";

import { ApiError, InternalApi } from "../src/api.js";
import { mediaDigestBody, sign } from "../src/signing.js";

const KEY = "chave-hmac-ficticia-0123456789abcdef";
const TOKEN = "token-de-servico-ficticio-123456";

function setup(status = 200, body: unknown = { results: [] }) {
  const calls: Array<{ url: string; init: RequestInit }> = [];
  const fetchImpl = vi.fn((url: string, init?: RequestInit) => {
    calls.push({ url, init: init ?? {} });
    return Promise.resolve(new Response(status === 204 ? null : JSON.stringify(body), { status }));
  });
  const api = new InternalApi("http://api:8000", TOKEN, KEY, fetchImpl as unknown as typeof fetch, () => 1_764_720_000_000);
  return { api, calls };
}

const header = (init: RequestInit, name: string) => (init.headers as Record<string, string>)[name] ?? "";

describe("InternalApi", () => {
  it("signs JSON requests with token, timestamp, nonce and body digest", async () => {
    const { api, calls } = setup();
    await api.ingest([]);
    const { url, init } = calls[0]!;
    expect(url).toBe("http://api:8000/internal/ingest/messages");
    expect(header(init, "x-junin-service-token")).toBe(TOKEN);
    expect(header(init, "x-junin-timestamp")).toBe("1764720000");
    const nonce = header(init, "x-junin-nonce");
    expect(header(init, "x-junin-signature")).toBe(sign(KEY, "1764720000", nonce, "POST", "/internal/ingest/messages", init.body as string));
  });

  it("signs GET with an empty body and uses a fresh nonce each time", async () => {
    const { api, calls } = setup(200, { connection_id: null, desired_state: "stopped", allowlist: [], audio_enabled: false });
    await api.getConfig();
    await api.getConfig();
    const [a, b] = calls;
    expect(header(a!.init, "x-junin-signature")).toBe(sign(KEY, "1764720000", header(a!.init, "x-junin-nonce"), "GET", "/internal/collector/config", ""));
    expect(header(a!.init, "x-junin-nonce")).not.toBe(header(b!.init, "x-junin-nonce"));
  });

  it("signs media uploads over identifiers plus raw bytes", async () => {
    const { api, calls } = setup(200, { media_id: "x", status: "pending" });
    const data = Buffer.from("OggS-ficticio");
    await api.uploadAudio("c1", "m1", 12, "audio/ogg", data);
    const { init } = calls[0]!;
    expect(init.body).toBeInstanceOf(FormData);
    expect(header(init, "x-junin-signature")).toBe(sign(KEY, "1764720000", header(init, "x-junin-nonce"), "POST", "/internal/ingest/media", mediaDigestBody("c1", "m1", 12, data)));
  });

  it("maps errors to codes and tells which ones are retryable", async () => {
    await expect(setup(409, { code: "collector_not_linked" }).api.ingest([])).rejects.toMatchObject({ status: 409, code: "collector_not_linked", retryable: false });
    await expect(setup(503, {}).api.ingest([])).rejects.toMatchObject({ status: 503, retryable: true });
    const down = new InternalApi("http://api:8000", TOKEN, KEY, () => Promise.reject(new TypeError("fetch failed")));
    const err = await down.heartbeat({ connection_id: "c", status: "ready" }).catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect((err as ApiError).retryable).toBe(true);
  });

  it("rejects a malformed config instead of trusting it", async () => {
    await expect(setup(200, { desired_state: "running" }).api.getConfig()).rejects.toMatchObject({ code: "invalid_config" });
  });
});
