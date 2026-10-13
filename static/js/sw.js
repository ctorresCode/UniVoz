// Service worker de UniVoz (se sirve en /sw.js desde foro/pwa.py, que rellena __VERSION__ y __PRECACHE__).
//  * Diseño (CSS, JS, fuentes, iconos) con huella en el nombre: de la caché, porque no cambian.
//  * Páginas: siempre de la red (son privadas y cambian); sin conexión se muestra /offline/.
//  * Notificaciones push: muestra el aviso y, al tocarlo, abre la página correspondiente.
const CACHE = 'univoz-__VERSION__';
const PAGINA_SIN_CONEXION = '/offline/';
const PRECARGA = __PRECACHE__;

self.addEventListener('install', (event) => {
  event.waitUntil(caches.open(CACHE).then((c) => c.addAll([PAGINA_SIN_CONEXION, ...PRECARGA])).then(() => self.skipWaiting()));
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys()
      .then((claves) => Promise.all(claves.filter((k) => k.startsWith('univoz-') && k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', (event) => {
  const peticion = event.request;
  if (peticion.method !== 'GET') return;
  const url = new URL(peticion.url);
  if (url.origin !== self.location.origin) return;

  // Solo archivos con huella en el nombre (output.c0d3f4170781.css): nunca cambian, así que la copia
  // guardada siempre es válida. Los demás (p. ej. en desarrollo) se piden siempre a la red.
  if (url.pathname.startsWith('/static/') && /\.[0-9a-f]{12}\.[a-z0-9]+$/.test(url.pathname)) {
    event.respondWith(
      caches.open(CACHE).then((c) => c.match(peticion).then((guardada) => guardada || fetch(peticion).then((r) => {
        if (r.ok) c.put(peticion, r.clone());
        return r;
      })))
    );
    return;
  }

  if (peticion.mode === 'navigate') {
    event.respondWith(fetch(peticion).catch(() => caches.match(PAGINA_SIN_CONEXION)));
  }
});

self.addEventListener('push', (event) => {
  let datos = {};
  try { datos = event.data ? event.data.json() : {}; } catch (e) { datos = { cuerpo: event.data && event.data.text() }; }
  event.waitUntil(self.registration.showNotification(datos.titulo || 'UniVoz', {
    body: datos.cuerpo || '',
    icon: '/static/img/icono-192.png',
    badge: '/static/img/badge-notificacion.png',  // silueta: Android solo usa la forma
    tag: datos.etiqueta || undefined,
    renotify: Boolean(datos.etiqueta),
    data: { url: datos.url || '/' },
  }));
});

self.addEventListener('notificationclick', (event) => {
  event.notification.close();
  const destino = new URL((event.notification.data && event.notification.data.url) || '/', self.location.origin).href;
  event.waitUntil(
    self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then((ventanas) => {
      for (const v of ventanas) {
        if (v.url.startsWith(self.location.origin) && 'focus' in v) {
          return v.navigate(destino).then((w) => (w || v).focus());
        }
      }
      return self.clients.openWindow(destino);
    })
  );
});
