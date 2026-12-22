/* TRACTO PULSO · Service Worker (PWA v1)
 * - Nunca cachea /api/ ni streams SSE (/stream)
 * - Network-first para HTML principal con pantalla offline amigable
 * - Stale-while-revalidate para estáticos versionados (/static/)
 */
const SW_VERSION = 'tracto-pulso-sw-v1';
const STATIC_CACHE = `${SW_VERSION}-static`;
const CORE_SHELL = [
  '/static/manifest.json',
  '/static/img/icon-192.png',
  '/static/img/icon-512.png',
  '/static/css/tailwind.min.css',
  '/static/css/app.css',
  '/static/css/mobile.css',
];

const OFFLINE_HTML = `<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Tracto Pulso · Sin conexión</title>
  <style>
    body { margin:0; font-family: system-ui, -apple-system, sans-serif; background:#0b1324; color:#f1f5f9;
           min-height:100vh; display:flex; align-items:center; justify-content:center; padding:24px; }
    .card { max-width:380px; width:100%; background:#111c33; border:1px solid #1e293b; border-radius:18px;
            padding:24px; text-align:center; box-shadow:0 20px 40px rgba(0,0,0,0.4); }
    .badge { display:inline-block; background:#074f69; color:#bae6fd; font-size:11px; font-weight:700;
             padding:4px 10px; border-radius:999px; margin-bottom:12px; }
    h1 { margin:0 0 8px; font-size:18px; font-weight:800; }
    p { margin:0 0 18px; font-size:13px; color:#94a3b8; line-height:1.5; }
    button { width:100%; border:none; background:#074f69; color:#fff; font-weight:700; font-size:14px;
             padding:12px 16px; border-radius:12px; cursor:pointer; }
  </style>
</head>
<body>
  <div class="card">
    <span class="badge">TRACTO PULSO</span>
    <h1>No se pudo conectar al servidor</h1>
    <p>Verifica tu conexión a internet o que el servidor FastAPI / túnel de oficina siga activo.</p>
    <button onclick="location.reload()">Reintentar conexión</button>
  </div>
</body>
</html>`;

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(STATIC_CACHE).then((cache) =>
      Promise.allSettled(CORE_SHELL.map((url) => cache.add(url)))
    ).then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((k) => k !== STATIC_CACHE).map((k) => caches.delete(k)))
    ).then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', (event) => {
  const req = event.request;
  if (req.method !== 'GET') return;

  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;

  // Nunca interceptar API, SSE o descargas dinámicas
  if (url.pathname.startsWith('/api/') || url.pathname.endsWith('/stream')) {
    return;
  }

  // Navegación HTML: Network-first con fallback offline
  if (req.mode === 'navigate' || url.pathname === '/') {
    event.respondWith(
      fetch(req).catch(() =>
        new Response(OFFLINE_HTML, {
          status: 503,
          headers: { 'Content-Type': 'text/html; charset=utf-8' },
        })
      )
    );
    return;
  }

  // Assets estáticos: Stale-while-revalidate
  if (url.pathname.startsWith('/static/')) {
    event.respondWith(
      caches.open(STATIC_CACHE).then(async (cache) => {
        const cached = await cache.match(req);
        const netPromise = fetch(req)
          .then((resp) => {
            if (resp && resp.ok && resp.status === 200) {
              cache.put(req, resp.clone());
            }
            return resp;
          })
          .catch(() => cached);
        return cached || netPromise;
      })
    );
  }
});
