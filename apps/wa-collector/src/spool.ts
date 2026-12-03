import { createCipheriv, createDecipheriv, hkdfSync, randomBytes } from "node:crypto";
import { mkdir, readFile, readdir, rename, rm, writeFile } from "node:fs/promises";
import { join } from "node:path";

import type { Envelope } from "./api.js";

const AAD = Buffer.from("junin-wa-spool-v1");

export interface SpoolItem {
  ref: string;
  envelope: Envelope;
  createdAt: number;
}

export function deriveSpoolKey(hmacKey: string): Buffer {
  return Buffer.from(hkdfSync("sha256", Buffer.from(hmacKey), Buffer.from("junin-wa-spool"), Buffer.from("aes-256-gcm"), 32));
}

/**
 * Local, encrypted (AES-256-GCM), bounded and expiring queue for envelopes the API could not take.
 * File names carry only a timestamp and random suffix: no ids, refs or content.
 */
export class Spool {
  private seq = 0;

  constructor(
    private readonly dir: string,
    private readonly key: Buffer,
    private readonly maxItems: number,
    private readonly ttlMs: number,
    private readonly clock: () => number = Date.now,
  ) {}

  async init(): Promise<void> {
    await mkdir(this.dir, { recursive: true, mode: 0o700 });
  }

  private encrypt(item: SpoolItem): Buffer {
    const iv = randomBytes(12);
    const c = createCipheriv("aes-256-gcm", this.key, iv);
    c.setAAD(AAD);
    const ct = Buffer.concat([c.update(JSON.stringify(item), "utf8"), c.final()]);
    return Buffer.concat([iv, c.getAuthTag(), ct]);
  }

  private decrypt(buf: Buffer): SpoolItem | null {
    try {
      const d = createDecipheriv("aes-256-gcm", this.key, buf.subarray(0, 12));
      d.setAAD(AAD);
      d.setAuthTag(buf.subarray(12, 28));
      return JSON.parse(Buffer.concat([d.update(buf.subarray(28)), d.final()]).toString("utf8")) as SpoolItem;
    } catch {
      return null;
    }
  }

  private async files(): Promise<string[]> {
    return (await readdir(this.dir)).filter((f) => f.endsWith(".spool")).sort();
  }

  async count(): Promise<number> {
    return (await this.files()).length;
  }

  /** Stores an item; returns how many old items were dropped to respect the limit. */
  async put(ref: string, envelope: Envelope): Promise<number> {
    const now = this.clock();
    const name = `${String(now).padStart(15, "0")}-${String(this.seq++ % 1e6).padStart(6, "0")}-${randomBytes(4).toString("hex")}.spool`;
    const tmp = join(this.dir, `.${name}.tmp`);
    await writeFile(tmp, this.encrypt({ ref, envelope, createdAt: now }), { mode: 0o600 });
    await rename(tmp, join(this.dir, name));
    const all = await this.files();
    const excess = all.length - this.maxItems;
    for (const f of all.slice(0, Math.max(0, excess))) await rm(join(this.dir, f), { force: true });
    return Math.max(0, excess);
  }

  /** Oldest first; expired or unreadable items are deleted and counted. */
  async take(limit: number): Promise<{ items: Array<{ file: string; item: SpoolItem }>; expired: number }> {
    const items: Array<{ file: string; item: SpoolItem }> = [];
    let expired = 0;
    for (const f of await this.files()) {
      if (items.length >= limit) break;
      const item = this.decrypt(await readFile(join(this.dir, f)));
      if (!item || this.clock() - item.createdAt > this.ttlMs) {
        await rm(join(this.dir, f), { force: true });
        expired++;
        continue;
      }
      items.push({ file: f, item });
    }
    return { items, expired };
  }

  async remove(file: string): Promise<void> {
    await rm(join(this.dir, file), { force: true });
  }

  /** Deletes items whose contact is no longer allowed (revocation). */
  async purge(keep: (ref: string) => boolean): Promise<number> {
    let removed = 0;
    for (const f of await this.files()) {
      const item = this.decrypt(await readFile(join(this.dir, f)));
      if (!item || !keep(item.ref)) {
        await rm(join(this.dir, f), { force: true });
        removed++;
      }
    }
    return removed;
  }

  async clear(): Promise<void> {
    for (const f of await this.files()) await rm(join(this.dir, f), { force: true });
  }
}
