// Offline support for the installed web app.
// - App shell and built assets: stale-while-revalidate.
// - Research data (/generated/): network first, cached copy when offline.
// - Never cached: /api/* and WebSocket traffic (photos, history, telemetry stay live and local).
const VERSION = "bst-v1";
const SHELL = ["/", "/index.html", "/manifest.webmanifest", "/icon.svg", "/bst-calibration-card.svg"];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(VERSION).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(
    caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== VERSION).map((k) => caches.delete(k))))
      .then(() => self.clients.claim()),
  );
});

self.addEventListener("fetch", (e) => {
  const req = e.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;
  if (url.pathname.startsWith("/api/") || url.pathname.startsWith("/ws/")) return;

  if (req.mode === "navigate") {
    // SPA: always serve the shell; fall back to cache offline.
    e.respondWith(fetch(req).then((r) => { put("/index.html", r.clone()); return r; }).catch(() => caches.match("/index.html")));
    return;
  }
  if (url.pathname.startsWith("/generated/")) {
    e.respondWith(fetch(req).then((r) => { if (r.ok) put(req, r.clone()); return r; }).catch(() => caches.match(req)));
    return;
  }
  e.respondWith(
    caches.match(req).then((hit) => {
      const net = fetch(req).then((r) => { if (r.ok) put(req, r.clone()); return r; }).catch(() => hit);
      return hit || net;
    }),
  );
});

function put(req, res) {
  caches.open(VERSION).then((c) => c.put(req, res)).catch(() => {});
}
