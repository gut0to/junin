import { createHash, createHmac, randomBytes } from "node:crypto";

/** Same message layout as the API: `${ts}.${nonce}.${METHOD}.${path}.${sha256(body)}`. */
export function sign(key: string, ts: string, nonce: string, method: string, path: string, body: Buffer | string): string {
  const digest = createHash("sha256").update(body).digest("hex");
  return createHmac("sha256", key).update(`${ts}.${nonce}.${method.toUpperCase()}.${path}.${digest}`).digest("hex");
}

export function newNonce(): string {
  return randomBytes(18).toString("hex"); // 36 chars, within the API's 16..128
}

export function nowSeconds(clock: () => number = Date.now): string {
  return String(Math.floor(clock() / 1000));
}

/** Bytes covered by the media upload signature: identifiers plus the raw file. */
export function mediaDigestBody(connectionId: string, externalId: string, durationS: number | null, data: Buffer): Buffer {
  return Buffer.concat([Buffer.from(`${connectionId}|${externalId}|${durationS ?? ""}|`), data]);
}
