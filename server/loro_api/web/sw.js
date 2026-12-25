const CACHE_NAME = 'loro-shell-v9';
// Without «/»: the page alone, without its styles and scripts, is worse than the offline page.
const SHELL_URLS = ['/manifest.webmanifest', '/icon-192.png', '/icon-512.png', '/static/api.js', '/static/ws.js'];

// Sin red una página de la app no puede abrirse: sus estilos y scripts no están en la caché (y no deben estarlo).
// Se muestra esta página propia, con sus estilos dentro y sin ningún dato del dueño.
function offlinePage() {
  const es = (self.navigator.language || 'en').toLowerCase().startsWith('es');
  const title = es ? 'Sin conexión' : 'You are offline';
  const text = es ? 'Loro no puede llegar a tu servidor. Comprueba la red o que el equipo esté encendido.' : 'Loro cannot reach your server. Check your network, or that your computer is on.';
  const retry = es ? 'Reintentar' : 'Try again';
  const html = '<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">'
    + '<meta name="color-scheme" content="dark"><title>Loro</title><style>'
    + 'body{margin:0;min-height:100dvh;display:grid;place-items:center;background:#0E0F14;color:#E6E8EE;font:16px system-ui,sans-serif;padding:24px;box-sizing:border-box}'
    + 'main{max-width:22rem;text-align:center}h1{font-size:1.25rem;margin:0 0 .5rem}p{margin:0 0 1.25rem;color:#A9AEBB;line-height:1.5}'
    + 'button{min-height:44px;padding:0 1.5rem;border:0;border-radius:999px;background:#22B45F;color:#04210F;font:inherit;font-weight:600}'
    + '</style></head><body><main><h1>' + title + '</h1><p>' + text + '</p><button onclick="location.reload()">' + retry + '</button></main></body></html>';
  return new Response(html, { status: 503, headers: { 'Content-Type': 'text/html; charset=utf-8', 'Cache-Control': 'no-store' } });
}

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => Promise.all(SHELL_URLS.map((u) => cache.add(u).catch(() => {}))))
  );
  self.skipWaiting();
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k)))
    )
  );
  self.clients.claim();
});

self.addEventListener('fetch', (event) => {
  const req = event.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;

  // Solo se guarda el armazón de la app (SHELL_URLS). Una navegación cualquiera
  // (descargas, vistas previas, registros) puede llevar datos del dueño y nunca se cachea.
  if (SHELL_URLS.includes(url.pathname)) {
    event.respondWith(
      fetch(req)
        .then((res) => {
          if (res && res.ok) {
            const copy = res.clone();
            caches.open(CACHE_NAME).then((cache) => cache.put(req, copy)).catch(() => {});
          }
          return res;
        })
        .catch(() => caches.match(req))
    );
  } else if (req.mode === 'navigate') {
    // Sin red, una página de la app muestra el aviso de «sin conexión»; nada autenticado sale de la caché.
    event.respondWith(fetch(req).catch(() => offlinePage()));
  }
});
