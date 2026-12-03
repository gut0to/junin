import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiError, api, buildQuery, errorMessage, setCsrfToken } from "./api";

function mockFetch(status: number, body: unknown) {
  const fn = vi.fn<(url: string, init?: RequestInit) => Promise<Response>>(async () => new Response(body === undefined ? null : JSON.stringify(body), { status, headers: { "content-type": "application/json" } }));
  vi.stubGlobal("fetch", fn);
  return fn;
}

afterEach(() => {
  vi.unstubAllGlobals();
  setCsrfToken(null);
});

describe("buildQuery", () => {
  it("drops empty values", () => {
    expect(buildQuery({ a: 1, b: "", c: undefined, d: null, e: false })).toBe("?a=1&e=false");
    expect(buildQuery({})).toBe("");
  });
});

describe("request", () => {
  it("sends CSRF only on unsafe methods and never caches", async () => {
    const fn = mockFetch(200, { ok: true });
    setCsrfToken("tok");
    await api.get("/x", { q: "a b" });
    await api.post("/y", { z: 1 });
    const [getUrl, getInit] = fn.mock.calls[0]!;
    expect(getUrl).toBe("/api/v1/x?q=a+b");
    expect((getInit?.headers as Record<string, string>)["X-CSRF-Token"]).toBeUndefined();
    expect(getInit?.cache).toBe("no-store");
    const [, postInit] = fn.mock.calls[1]!;
    expect((postInit?.headers as Record<string, string>)["X-CSRF-Token"]).toBe("tok");
    expect(postInit?.body).toBe('{"z":1}');
  });

  it("maps problem+json errors", async () => {
    mockFetch(409, { code: "version_conflict", detail: "Alterado em outro lugar." });
    await expect(api.patch("/t/1", { version: 1 })).rejects.toMatchObject({ status: 409, code: "version_conflict", message: "Alterado em outro lugar." });
  });

  it("explains validation errors with the field", async () => {
    mockFetch(422, { code: "validation_error", detail: "Verifique os campos informados.", errors: [{ loc: ["body", "title"], msg: "obrigatório" }] });
    const err = await api.post("/t", {}).catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(errorMessage(err)).toBe("Verifique os campos informados. (title: obrigatório)");
  });

  it("reports network failures honestly", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => Promise.reject(new TypeError("Failed to fetch"))));
    await expect(api.get("/x")).rejects.toMatchObject({ code: "network_error" });
  });

  it("returns undefined for 204", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(null, { status: 204 })));
    await expect(api.del("/x")).resolves.toBeUndefined();
  });
});
