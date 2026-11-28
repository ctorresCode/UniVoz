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

// Llamadas (usuarios/llamadas.py): el aviso trae botones Contestar/Rechazar, no se quita solo, vibra
// como una llamada y se repite mientras suena (misma etiqueta). {cerrar: true} quita el aviso que
// sonaba (ya se contestó o se rechazó en otro dispositivo). Ya en la llamada, el aviso “En llamada”
// con el tiempo y “Colgar” lo pone la propia página (static/js/llamadas.js).
const MAX_LINEAS = 6;  // mensajes que se ven en una notificación de chat; los de antes quedan como “...”
self.addEventListener('push', (event) => {
  // Con UniVoz cerrada, el navegador no busca versión nueva de este archivo hasta pasadas 24 h: se busca
  // aquí (sin esperar), así tras un despliegue el siguiente aviso ya usa la versión nueva.
  self.registration.update().catch(() => {});
  let datos = {};
  try { datos = event.data ? event.data.json() : {}; } catch (e) { datos = { cuerpo: event.data && event.data.text() }; }
  const etiqueta = datos.etiqueta || undefined;

  if (datos.cerrar) {
    // El navegador exige mostrar algo por cada push: reemplaza en silencio al que sonaba y se quita. En
    // Android a veces aún no está en la lista justo después de mostrarlo (y se quedaba un “UniVoz” vacío):
    // se busca y se cierra durante unos segundos.
    const quitar = async () => {
      for (let i = 0; i < 20; i++) {
        (await self.registration.getNotifications({ tag: etiqueta })).forEach((a) => a.close());
        await new Promise((r) => setTimeout(r, 150));
      }
    };
    event.waitUntil(
      self.registration.showNotification(datos.titulo || 'UniVoz', {
        body: datos.cuerpo || '', tag: etiqueta, silent: true,
        icon: '/static/img/icono-192.png', badge: '/static/img/badge-notificacion.png',
      }).then(quitar)
    );
    return;
  }

  event.waitUntil(
    self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then(async (ventanas) => {
      // Con UniVoz a la vista, la llamada ya se ve en la pantalla: el aviso no suena encima.
      const aLaVista = ventanas.some((v) => v.visibilityState === 'visible');
      // Mirando justo ese chat: el mensaje ya aparece en la pantalla, no hace falta aviso (como en WhatsApp)
      const destino = new URL(datos.url || '/', self.location.origin).pathname;
      const mirandoEseChat = !datos.llamada && destino.startsWith('/mensajes/') && destino !== '/mensajes/'
        && ventanas.some((v) => v.visibilityState === 'visible' && v.focused && new URL(v.url).pathname === destino);
      if (mirandoEseChat) {
        if (etiqueta) (await self.registration.getNotifications({ tag: etiqueta })).forEach((n) => n.close());
        return undefined;
      }
      let titulo = datos.titulo || 'UniVoz';
      let cuerpo = datos.cuerpo || '';
      let lineas = null;
      let total = 1;
      // Mensajes (foro/push.py extra “acumular”): como en WhatsApp, cada mensaje se añade DEBAJO de los anteriores en
      // la notificación de ese chat (al deslizarla se ven todos), con cuántos van en el título. Se vacía al tocarla o
      // al abrir el chat (static/js/pwa.js).
      if (datos.acumular && etiqueta) {
        const anterior = (await self.registration.getNotifications({ tag: etiqueta }))[0];
        const previas = (anterior && anterior.data && anterior.data.lineas) || [];
        total = ((anterior && anterior.data && anterior.data.total) || 0) + 1;
        lineas = previas.concat(datos.grupo ? `${datos.remitente}: ${cuerpo}` : cuerpo).slice(-MAX_LINEAS);
        cuerpo = (total > lineas.length ? '...\n' : '') + lineas.join('\n');
        if (total > 1) titulo = `${datos.grupo || datos.remitente}: ${total} mensajes nuevos`;
      }
      const opciones = {
        body: cuerpo,
        // La foto de quien escribe, da like o llama (foro/push.py foto_de); sin foto, el logo
        icon: datos.icono || '/static/img/icono-192.png',
        badge: '/static/img/badge-notificacion.png',  // silueta: Android solo usa la forma
        tag: etiqueta,
        renotify: Boolean(etiqueta),
        data: { url: datos.url || '/', llamada: datos.llamada || null, lineas: lineas, total: total },
      };
      // Otro mensaje del mismo chat dentro del minuto (foro/push.py repetir_en_silencio): cambia el aviso
      // por el último mensaje sin volver a sonar ni vibrar
      if (datos.silencioso) { opciones.silent = true; opciones.renotify = false; }
      if (datos.acciones) opciones.actions = datos.acciones.slice(0, 2);
      if (datos.insistente) opciones.requireInteraction = true;
      if (datos.vibrar && !aLaVista) opciones.vibrate = datos.vibrar;
      if (datos.llamada && aLaVista) opciones.silent = true;
      return self.registration.showNotification(titulo, opciones);
    })
  );
});

// El navegador a veces renueva el registro de avisos (p. ej. Android al actualizar Chrome). Se saca uno nuevo
// con la misma clave; static/js/pwa.js se lo da al servidor la próxima vez que se abra UniVoz.
self.addEventListener('pushsubscriptionchange', (event) => {
  const opciones = event.oldSubscription && event.oldSubscription.options;
  if (!opciones || !opciones.applicationServerKey) return;
  event.waitUntil(self.registration.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: opciones.applicationServerKey }).catch(() => {}));
});

self.addEventListener('notificationclick', (event) => {
  event.notification.close();
  const datos = event.notification.data || {};
  const llamada = datos.llamada;
  // Aviso “En llamada con X” (static/js/llamadas.js): “Colgar” lo hace la página que lleva la llamada;
  // tocar el aviso vuelve a ella tal como está (sin navegar: la llamada no se corta).
  if (datos.enCurso) {
    event.waitUntil(
      self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then((ventanas) => {
        const propias = ventanas.filter((v) => v.url.startsWith(self.location.origin) && v.frameType !== 'nested');
        if (event.action === 'colgar') { propias.forEach((v) => v.postMessage({ tipo: 'colgar' })); return; }
        const v = propias.find((x) => x.url === datos.url) || propias[0];
        return v ? v.focus() : self.clients.openWindow(datos.url || '/');
      })
    );
    return;
  }
  // “Rechazar” sin abrir UniVoz (con el código de un solo uso que trajo el aviso)
  if (event.action === 'rechazar' && llamada && llamada.rechazar) {
    event.waitUntil(fetch(llamada.rechazar, { method: 'POST', credentials: 'include', headers: { 'X-Requested-With': 'XMLHttpRequest' } }).catch(() => {}));
    return;
  }
  const ruta = event.action === 'contestar' && llamada ? llamada.contestar : (datos.url || '/');
  const destino = new URL(ruta, self.location.origin).href;
  event.waitUntil(
    self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then(async (ventanas) => {
      for (const v of ventanas) {
        if (v.url.startsWith(self.location.origin) && 'focus' in v && v.frameType !== 'nested') {
          // Primero se pregunta a la página: si hay una llamada en marcha, abre esto sin cortarla
          // (static/js/llamadas.js, “modo marco”). Si no contesta (página sin sesión o vieja), se navega.
          const respondio = await new Promise((resolver) => {
            const canal = new MessageChannel();
            canal.port1.onmessage = () => resolver(true);
            setTimeout(() => resolver(false), 700);
            v.postMessage({ tipo: 'abrir', url: destino }, [canal.port2]);
          });
          if (respondio) return v.focus();
          return v.navigate(destino).then((w) => (w || v).focus());
        }
      }
      return self.clients.openWindow(destino);
    })
  );
});
