// Installation only. Never cache client, document, payment, authentication or stock data.
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', (event) => event.waitUntil(self.clients.claim()));
self.addEventListener('fetch', (event) => {
  const url = new URL(event.request.url);
  if (event.request.method !== 'GET' || event.request.mode !== 'navigate' || url.origin !== self.location.origin || url.pathname.startsWith('/api/')) return;
  event.respondWith(fetch(event.request, {cache:'no-store'}).catch(() => new Response(
    '<!doctype html><html lang="fr"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Connexion indisponible</title><body style="font:16px system-ui;color:#16392f;background:#f2f6f4;padding:32px;max-width:600px;margin:auto"><h1>Connexion indisponible</h1><p>Reconnectez-vous au serveur EMOSTOCK pour consulter les données ou effectuer une opération. Aucune vente hors connexion n’est enregistrée.</p><a href="/" style="color:#0b6b54;font-weight:bold">Réessayer</a></body></html>',
    {status:503,headers:{'Content-Type':'text/html; charset=utf-8','Cache-Control':'no-store'}}
  )));
});
