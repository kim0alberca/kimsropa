const CACHE = 'kims-static-v3';
const ASSETS = /^(?:banner-bienvenida\.jpg|logo-original-kims\.png|(?:coleccion|carrusel)-[a-z]+\.webp)$/;
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', event => event.waitUntil((async () => {
  for (const key of await caches.keys()) {
    if (key.startsWith('kims-static-') && key !== CACHE) await caches.delete(key);
  }
  await self.clients.claim();
})()));
self.addEventListener('fetch', event => {
  const req = event.request;
  const url = new URL(req.url);
  const scope = new URL(self.registration.scope);
  if (req.method !== 'GET' || url.origin !== scope.origin || !url.pathname.startsWith(scope.pathname) || url.search || !ASSETS.test(url.pathname.slice(scope.pathname.length))) return;
  event.respondWith((async () => {
    try {
      const response = await fetch(req);
      if (response.ok && (response.headers.get('content-type') || '').startsWith('image/')) {
        try { await (await caches.open(CACHE)).put(req, response.clone()); } catch (_) {}
      }
      return response;
    } catch (error) {
      const cached = await (await caches.open(CACHE)).match(req);
      if (cached) return cached;
      throw error;
    }
  })());
});
