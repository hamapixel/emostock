/* Generated build values. Only public, immutable assets may enter Cache Storage. */
const VERSION = '__EMOSTOCK_BUILD__';
const ASSETS = new Set(/*__EMOSTOCK_ASSETS__*/ []);
const CACHE = 'emostock-static-' + VERSION;
const OFFLINE = '/offline.html';
self.addEventListener('install', event => {
  event.waitUntil(caches.open(CACHE).then(cache => cache.addAll([OFFLINE, '/offline.css', '/icon-192.png', '/icon-512.png'].map(path=>new Request(path,{cache:'reload'})))));
  // Do not interrupt an open sale. Waiting workers activate when old tabs close.
});
self.addEventListener('activate', event => {
  event.waitUntil((async () => {
    for (const name of await caches.keys()) {
      if (name.startsWith('emostock-static-') && name !== CACHE) await caches.delete(name);
    }
    await self.clients.claim();
  })());
});
self.addEventListener('fetch', event => {
  const request = event.request;
  const url = new URL(request.url);
  // APIs, writes, login, documents, backups and cross-origin resources never enter the cache.
  if (request.method !== 'GET' || url.origin !== self.location.origin || url.pathname.startsWith('/api/') || url.search || request.headers.has('Range')) return;
  if (request.mode === 'navigate') {
    event.respondWith((async () => {
      try {
        const response = await fetch(request, {cache:'no-store'});
        if (![502,503,504].includes(response.status)) return response;
      } catch (_) { /* disconnected */ }
      return (await caches.open(CACHE)).match(OFFLINE).then(response => response || new Response('Serveur EMOSTOCK indisponible. Reconnectez-vous.', {status:503, headers:{'Content-Type':'text/plain; charset=utf-8','Cache-Control':'no-store'}}));
    })());
    return;
  }
  if (!ASSETS.has(url.pathname) && !['/offline.css','/icon-192.png','/icon-512.png'].includes(url.pathname)) return;
  event.respondWith((async () => {
    const cache = await caches.open(CACHE);
    const cached = await cache.match(request);
    if (cached) return cached;
    const response = await fetch(request, {cache:'no-store'});
    if (response.ok && !response.redirected && response.type === 'basic' && !/text\/html/i.test(response.headers.get('Content-Type') || '')) {
      await cache.put(request, response.clone()).catch(()=>{});
    }
    return response;
  })());
});
