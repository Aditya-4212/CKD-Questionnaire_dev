/* Service worker: lets phones install the app and opens it quickly.
   - Pages: always from the network (so a new version shows at once); the last copy only when offline.
   - /assets/*: built files with a content hash in their names, so a stored copy is always right.
   - /api/* and everything else: straight to the network, never stored (answers and logins stay on the server). */
const CACHE = "rq-shell-v1";

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(CACHE).then((c) => c.addAll(["/", "/manifest.webmanifest", "/icon-192.png"])).catch(() => {}));
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  const url = new URL(req.url);
  if (req.method !== "GET" || url.origin !== self.location.origin || url.pathname.startsWith("/api/")) return;
  if (req.mode === "navigate") {
    event.respondWith(fetch(req).then((res) => {
      if (res.ok && url.pathname === "/") caches.open(CACHE).then((c) => c.put("/", res.clone()));
      return res;
    }).catch(() => caches.match("/").then((hit) => hit || Response.error())));
    return;
  }
  if (url.pathname.startsWith("/assets/")) {
    event.respondWith(caches.match(req).then((hit) => hit || fetch(req).then((res) => {
      if (res.ok) caches.open(CACHE).then((c) => c.put(req, res.clone()));
      return res;
    })));
  }
});
