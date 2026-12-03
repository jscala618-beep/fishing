/* CA Fishing Map: keeps the app working with no cell signal.
   - The app page: tries the network first (so updates arrive), falls back to the saved copy.
   - Map library and fonts: saved once, used from the phone.
   - Map background tiles: saved as you look at them (up to about 3,000), reused offline.
   Lake and river shapes and county lookups are saved by the app itself. */
const APP = 'cafish-app-v1', LIB = 'cafish-lib-v1', TILES = 'cafish-tiles-v1';
const LIBS = [
  'https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.min.js',
  'https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.min.css'
];

self.addEventListener('install', e => {
  e.waitUntil((async () => {
    const app = await caches.open(APP);
    await app.addAll(['./', './index.html']).catch(() => {});
    const lib = await caches.open(LIB);
    for (const u of LIBS) { try { await lib.put(u, await fetch(u, { mode: 'cors' })); } catch (_) {} }
    self.skipWaiting();
  })());
});

self.addEventListener('activate', e => {
  e.waitUntil((async () => {
    for (const k of await caches.keys()) if (![APP, LIB, TILES].includes(k)) await caches.delete(k);
    await self.clients.claim();
  })());
});

function timeout(ms) { return new Promise((_, rej) => setTimeout(() => rej(new Error('timeout')), ms)); }

async function trimTiles() {
  const c = await caches.open(TILES), keys = await c.keys();
  for (let i = 0; i < keys.length - 3000; i++) await c.delete(keys[i]);
}

self.addEventListener('fetch', e => {
  const req = e.request, url = new URL(req.url);
  if (req.method !== 'GET') return;

  // the app page itself: network first (4 s), then the saved copy
  if (req.mode === 'navigate' || (url.origin === location.origin && /(\/|index\.html)$/.test(url.pathname))) {
    e.respondWith((async () => {
      const app = await caches.open(APP);
      try {
        const res = await Promise.race([fetch(req, { cache: 'no-cache' }), timeout(4000)]);
        if (res.ok) app.put('./index.html', res.clone());
        return res;
      } catch (_) {
        return (await app.match('./index.html')) || (await app.match('./')) || Response.error();
      }
    })());
    return;
  }

  // map library and fonts: phone copy first
  if (url.hostname === 'cdnjs.cloudflare.com' || url.hostname.endsWith('fonts.googleapis.com') || url.hostname.endsWith('fonts.gstatic.com')) {
    e.respondWith((async () => {
      const lib = await caches.open(LIB);
      const hit = await lib.match(req);
      if (hit) return hit;
      try { const res = await fetch(req); if (res.ok || res.type === 'opaque') lib.put(req, res.clone()); return res; }
      catch (_) { return Response.error(); }
    })());
    return;
  }

  // map background tiles: saved as you view them
  if (url.hostname === 'tile.openstreetmap.org') {
    e.respondWith((async () => {
      const c = await caches.open(TILES);
      const hit = await c.match(req);
      if (hit) return hit;
      try {
        const res = await fetch(req);
        if (res.ok) { c.put(req, res.clone()); if (Math.random() < 0.02) trimTiles(); }
        return res;
      } catch (_) { return new Response('', { status: 504 }); }
    })());
  }
  // everything else (USGS, county lookup) goes straight through; the app keeps its own saved copies
});
