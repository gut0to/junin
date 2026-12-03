/* Junin service worker.
 * - Caches only the static shell (offline page, icons, manifest, hashed build assets).
 * - Never caches the API, private pages, messages, notes or QR codes.
 * - Shows Web Push notifications with the generic payload sent by the server.
 */
const VERSION = "junin-sw-v1";
const SHELL = ["/offline.html", "/manifest.webmanifest", "/icons/icon.svg", "/icons/icon-192.png", "/icons/icon-512.png"];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches
      .open(VERSION)
      .then((cache) => cache.addAll(SHELL))
      .then(() => self.skipWaiting()),
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== VERSION).map((k) => caches.delete(k))))
      .then(() => self.clients.claim()),
  );
});

function isPrivate(url) {
  return url.pathname.startsWith("/api/") || url.pathname.startsWith("/mcp") || url.pathname.startsWith("/health") || url.pathname.startsWith("/internal");
}

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin || isPrivate(url)) return; // network only, never cached

  if (req.mode === "navigate") {
    // Pages always come from the network; offline shows an honest offline page.
    event.respondWith(fetch(req).catch(() => caches.match("/offline.html")));
    return;
  }

  if (url.pathname.startsWith("/_next/static/") || SHELL.includes(url.pathname)) {
    // Content-hashed, public build assets: cache-first.
    event.respondWith(
      caches.match(req).then(
        (hit) =>
          hit ||
          fetch(req).then((resp) => {
            if (resp.ok && resp.type === "basic") {
              const copy = resp.clone();
              caches.open(VERSION).then((cache) => cache.put(req, copy));
            }
            return resp;
          }),
      ),
    );
  }
});

function safePath(raw) {
  try {
    const u = new URL(raw || "/inbox", self.location.origin);
    return u.origin === self.location.origin ? u.pathname + u.search : "/inbox";
  } catch {
    return "/inbox";
  }
}

self.addEventListener("push", (event) => {
  let data = {};
  try {
    data = event.data ? event.data.json() : {};
  } catch {
    data = {};
  }
  const title = data.title || "Junin";
  const options = {
    body: data.body || "Você tem uma atualização importante.",
    icon: "/icons/icon-192.png",
    badge: "/icons/icon-192.png",
    tag: data.event_id || undefined, // same event replaces instead of duplicating
    renotify: false,
    data: { url: safePath(data.url) },
  };
  event.waitUntil(self.registration.showNotification(title, options));
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const target = safePath(event.notification.data && event.notification.data.url);
  event.waitUntil(
    self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((list) => {
      for (const client of list) {
        if (new URL(client.url).origin === self.location.origin && "focus" in client) {
          client.navigate(target);
          return client.focus();
        }
      }
      return self.clients.openWindow(target);
    }),
  );
});

self.addEventListener("pushsubscriptionchange", () => {
  // The server removes expired subscriptions on 404/410; the user re-enables in Ajustes.
});
