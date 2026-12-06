/* LivBNB Tracker : service worker de la version hébergée de BNB.
   Il garde l'interface en cache pour un démarrage rapide, même avec un réseau faible.
   Les données (api/), l'installation et les photos passent toujours par le réseau. */
const CACHE = 'livbnb-v1';
const SHELL = ['./', './index.html', './bnb-local.js', './livbnb.webmanifest', './icons/livbnb-192.png', './icons/livbnb-512.png'];

self.addEventListener('install', e => {
  e.waitUntil(caches.open(CACHE).then(c => c.addAll(SHELL)).then(() => self.skipWaiting()));
});
self.addEventListener('activate', e => {
  e.waitUntil(caches.keys().then(k => Promise.all(k.filter(x => x !== CACHE).map(x => caches.delete(x)))).then(() => self.clients.claim()));
});
self.addEventListener('fetch', e => {
  const u = new URL(e.request.url);
  if (e.request.method !== 'GET' || u.origin !== location.origin || /\/(api|install|uploads|downloads)\//.test(u.pathname)) return;
  e.respondWith(
    fetch(e.request)
      .then(r => { if (r.ok) { const c = r.clone(); caches.open(CACHE).then(x => x.put(e.request, c)); } return r; })
      .catch(() => caches.match(e.request, { ignoreSearch: true }).then(r => r || caches.match('./index.html')))
  );
});
