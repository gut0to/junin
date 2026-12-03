export interface CollectorSettings {
  mode: string;
  apiUrl: string;
  serviceToken: string;
  hmacKey: string;
  sessionDir: string;
  spoolDir: string;
  spoolMaxItems: number;
  spoolTtlMs: number;
  pollMs: number;
  configMaxAgeMs: number;
  maxReconnects: number;
  chromiumPath: string | undefined;
  chromiumNoSandbox: boolean;
}

export class ConfigError extends Error {}

function int(env: NodeJS.ProcessEnv, name: string, def: number, min: number, max: number): number {
  const raw = env[name];
  if (raw === undefined || raw === "") return def;
  const n = Number(raw);
  if (!Number.isInteger(n) || n < min || n > max) throw new ConfigError(`${name} deve ser inteiro entre ${min} e ${max}.`);
  return n;
}

/** Validates the environment at boot; fails with a clear message instead of starting half-configured. */
export function loadSettings(env: NodeJS.ProcessEnv = process.env): CollectorSettings {
  const mode = env.WA_MODE ?? "disabled";
  const s: CollectorSettings = {
    mode,
    apiUrl: (env.API_INTERNAL_URL ?? "http://api:8000").replace(/\/+$/, ""),
    serviceToken: env.WA_SERVICE_TOKEN ?? "",
    hmacKey: env.WA_HMAC_KEY ?? "",
    sessionDir: env.WA_SESSION_DIR ?? "/data/session",
    spoolDir: env.WA_SPOOL_DIR ?? "/data/spool",
    spoolMaxItems: int(env, "WA_SPOOL_MAX_ITEMS", 5000, 10, 100_000),
    spoolTtlMs: int(env, "WA_SPOOL_TTL_HOURS", 72, 1, 720) * 3_600_000,
    pollMs: int(env, "WA_POLL_SECONDS", 15, 5, 300) * 1000,
    configMaxAgeMs: int(env, "WA_CONFIG_MAX_AGE_SECONDS", 90, 15, 900) * 1000,
    maxReconnects: int(env, "WA_MAX_RECONNECTS", 5, 0, 20),
    chromiumPath: env.PUPPETEER_EXECUTABLE_PATH || undefined,
    chromiumNoSandbox: env.CHROMIUM_NO_SANDBOX === "true",
  };
  if (mode !== "web") return s;
  if (s.serviceToken.length < 24) throw new ConfigError("WA_SERVICE_TOKEN ausente ou curto (mínimo 24 caracteres).");
  if (s.hmacKey.length < 32) throw new ConfigError("WA_HMAC_KEY ausente ou curta (mínimo 32 caracteres).");
  if (!/^https?:\/\//.test(s.apiUrl)) throw new ConfigError("API_INTERNAL_URL inválida.");
  if (s.configMaxAgeMs < s.pollMs * 2) throw new ConfigError("WA_CONFIG_MAX_AGE_SECONDS deve ser ao menos o dobro de WA_POLL_SECONDS.");
  return s;
}
