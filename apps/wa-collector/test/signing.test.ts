import { describe, expect, it } from "vitest";

import { mediaDigestBody, newNonce, sign } from "../src/signing.js";

// Vectors produced by the API's own `junin.modules.integrations.signature` (Python).
const KEY = "chave-hmac-ficticia-0123456789abcdef";

describe("signing", () => {
  it("matches the API signature for JSON bodies (method is upper-cased)", () => {
    expect(sign(KEY, "1764720000", "nonce-ficticio-1234567890", "post", "/internal/ingest/messages", '{"envelopes":[]}')).toBe(
      "fd53d04b11187b578f791d5ec7de12828a65d9d623c080de8e55793c16d50af2",
    );
  });

  it("matches the API signature for media uploads (ids + raw bytes)", () => {
    const body = mediaDigestBody("c1", "m1", 12, Buffer.from([0, 1, 2, 255]));
    expect(sign(KEY, "1764720000", "nonce-ficticio-1234567890", "POST", "/internal/ingest/media", body)).toBe(
      "1b9ec95231cd095fbaa03bc7f5d3d816913d87156887e2f47e79511a9036bb9a",
    );
  });

  it("generates unique nonces inside the API's accepted length", () => {
    const a = newNonce();
    expect(a).toHaveLength(36);
    expect(a).not.toBe(newNonce());
  });
});
