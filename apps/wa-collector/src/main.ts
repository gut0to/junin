import { InternalApi } from "./api.js";
import { Collector } from "./collector.js";
import { ConfigError, loadSettings } from "./config.js";
import { jsonLogger as log } from "./log.js";
import { Spool, deriveSpoolKey } from "./spool.js";

async function main(): Promise<number> {
  let settings;
  try {
    settings = loadSettings();
  } catch (e) {
    log.log("error", "config_invalid", { message: e instanceof ConfigError ? e.message : "unknown" });
    return 1;
  }
  if (settings.mode !== "web") {
    log.log("info", "collector_disabled", { wa_mode: settings.mode });
    return 0;
  }
  const spool = new Spool(settings.spoolDir, deriveSpoolKey(settings.hmacKey), settings.spoolMaxItems, settings.spoolTtlMs);
  await spool.init();
  const { WebAdapter } = await import("./adapters/web.js");
  const collector = new Collector({
    api: new InternalApi(settings.apiUrl, settings.serviceToken, settings.hmacKey),
    createAdapter: () => new WebAdapter(settings),
    spool,
    log,
    options: { pollMs: settings.pollMs, configMaxAgeMs: settings.configMaxAgeMs, maxReconnects: settings.maxReconnects },
  });
  const stop = (signal: string) => {
    log.log("info", "shutdown", { signal });
    void collector.shutdown().finally(() => process.exit(0));
  };
  // whatsapp-web.js re-injects on page navigation without awaiting; a failure there (detached frame,
  // inject timeout) would otherwise kill the process and lose messages until the container restarts.
  const crashed = (e: unknown) => {
    log.log("error", "adapter_unhandled_error", { code: e instanceof Error ? e.name : "unknown", detail: e instanceof Error ? e.message.slice(0, 200) : undefined });
    void collector.adapterCrashed();
  };
  process.on("unhandledRejection", crashed);
  process.on("uncaughtException", crashed);
  process.once("SIGTERM", () => stop("SIGTERM"));
  process.once("SIGINT", () => stop("SIGINT"));
  log.log("info", "collector_started", { poll_ms: settings.pollMs });
  await collector.run();
  return 0;
}

main().then(
  (code) => process.exit(code),
  (e: unknown) => {
    log.log("error", "collector_crashed", { code: e instanceof Error ? e.name : "unknown" });
    process.exit(1);
  },
);
