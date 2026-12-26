/* SuperMart Ops Console Service Worker
 * Security invariant: NEVER cache /api/*, /dashboard, /miniapp, or any authenticated JSON/PII response.
 * Cache strictly holds versioned static app-shell assets only.
 */
const CACHE_NAME = "supermart-ops-shell-v2";
const STATIC_ASSETS = [
  "/app",
  "/app.css",
  "/app.js",
  "/manifest.json",
  "/offline.html",
  "/icons/icon-192.png",
  "/icons/icon-512.png",
  "/icons/icon.svg"
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => cache.addAll(STATIC_ASSETS)).then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k)))
    ).then(() => self.clients.claim())
  );
});

self.addEventListener("message", (event) => {
  if (event.data && event.data.type === "SKIP_WAITING") {
    self.skipWaiting();
  }
});

function isUncacheablePath(pathname) {
  return (
    pathname.startsWith("/api/") ||
    pathname === "/api" ||
    pathname.startsWith("/dashboard") ||
    pathname.startsWith("/miniapp") ||
    pathname.startsWith("/health") ||
    pathname.startsWith("/metrics")
  );
}

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") return;

  const url = new URL(req.url);
  // Only handle same-origin requests
  if (url.origin !== self.location.origin) return;

  // SECURITY: Strictly network-only for APIs, auth, and live HTML metrics
  if (isUncacheablePath(url.pathname)) {
    return;
  }

  // Navigation requests: network-first with cached shell / offline fallback
  if (req.mode === "navigate") {
    event.respondWith(
      fetch(req)
        .then((res) => {
          if (res.ok && url.pathname === "/app") {
            const copy = res.clone();
            caches.open(CACHE_NAME).then((c) => c.put("/app", copy));
          }
          return res;
        })
        .catch(() => caches.match("/app").then((m) => m || caches.match("/offline.html")))
    );
    return;
  }

  // Static app-shell assets: cache-first with background refresh
  event.respondWith(
    caches.match(req).then((cached) => {
      const fetchPromise = fetch(req)
        .then((res) => {
          if (res && res.ok && STATIC_ASSETS.includes(url.pathname)) {
            const copy = res.clone();
            caches.open(CACHE_NAME).then((c) => c.put(req, copy));
          }
          return res;
        })
        .catch(() => cached);
      return cached || fetchPromise;
    })
  );
});
