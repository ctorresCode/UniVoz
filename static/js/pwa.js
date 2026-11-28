// UniVoz como app: registra el service worker, ofrece "Instalar app" (Android/PC: el aviso del
// navegador; iPhone: instrucciones de Safari) y activa las notificaciones push.
//
//   [data-pwa-instalar]   botones que instalan la app (ocultos si no se puede o ya está instalada)
//   [data-pwa-push]       botón que activa / desactiva las notificaciones (texto en [data-pwa-push-texto])
//   [data-pwa-push-aviso] tarjeta “Activa las notificaciones” (sin ellas no llegan las llamadas con UniVoz
//                         cerrada); sale si este dispositivo puede y aún no las tiene; “Ahora no” la calla 14 días
//   #pwa-banner           aviso flotante en el móvil para instalar (se puede cerrar)
//   #dialogo-ios          instrucciones para iPhone / iPad
(function () {
  const CLAVE_BANNER = 'univoz:pwa-banner-cerrado';
  const CLAVE_AVISO_PUSH = 'univoz:push-aviso-cerrado';
  const DIAS_AVISO_PUSH = 14;
  const cfg = window.UNIVOZ_PWA || {};
  const esIOS = /iphone|ipad|ipod/i.test(navigator.userAgent) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
  const instalada = window.matchMedia('(display-mode: standalone)').matches || window.navigator.standalone === true;
  const esMovil = window.matchMedia('(pointer: coarse)').matches;
  let avisoInstalar = null;

  const todos = (sel) => Array.from(document.querySelectorAll(sel));
  const aviso = (texto, tipo) => { if (window.mostrarToast) window.mostrarToast(texto, tipo || 'ok'); };

  // ---------- Service worker ----------
  // El navegador solo busca una versión nueva de sw.js al cargar una página, y la app instalada casi nunca
  // se recarga (Android la retoma tal como estaba): tras un despliegue, las notificaciones seguían con la
  // versión vieja. Por eso se busca también al volver a UniVoz y cada 30 min; la nueva se activa al momento
  // (skipWaiting en sw.js), sin desactivar y activar las notificaciones.
  // Si el navegador no lo deja instalar (navegador dentro de WhatsApp/Instagram, modo privado, certificado no
  // válido...), no hay notificaciones: se dice así en vez de quedarse en “Comprobando...”.
  let swFallo = false;
  window.addEventListener('load', () => {
    if (!('serviceWorker' in navigator)) { actualizarPush(); return; }
    navigator.serviceWorker.register('/sw.js', { scope: '/' }).catch(() => null).then((reg) => {
      if (!reg) { swFallo = true; return actualizarPush(); }
      const buscarVersion = () => { reg.update().catch(() => {}); };
      document.addEventListener('visibilitychange', () => { if (!document.hidden) buscarVersion(); });
      setInterval(buscarVersion, 30 * 60 * 1000);
      quitarAvisosDeEsteChat();
      document.addEventListener('visibilitychange', () => { if (!document.hidden) quitarAvisosDeEsteChat(); });
      return actualizarPush().then(sincronizarPush).then(ofrecerBienvenida);
    }).catch(() => {});
  });

  // Al abrir un chat (o volver a UniVoz con él abierto), su notificación con los mensajes acumulados (sw.js) ya
  // no hace falta: se quita, y la próxima empieza de cero, como en WhatsApp.
  async function quitarAvisosDeEsteChat() {
    const ruta = decodeURI(location.pathname);
    if (!ruta.startsWith('/mensajes/') || ruta === '/mensajes/') return;
    try {
      const reg = await navigator.serviceWorker.getRegistration();
      if (!reg) return;
      (await reg.getNotifications()).forEach((n) => {
        const url = n.data && n.data.url;
        if (url && decodeURI(new URL(url, location.origin).pathname) === ruta) n.close();
      });
    } catch (e) { /* sin notificaciones en este navegador */ }
  }

  // ---------- Instalar ----------
  function mostrarInstalar(si) {
    todos('[data-pwa-instalar]').forEach((b) => b.classList.toggle('hidden', !si));
    const banner = document.getElementById('pwa-banner');
    let cerrado = false;
    try { cerrado = localStorage.getItem(CLAVE_BANNER) === '1'; } catch (e) {}
    if (banner) banner.classList.toggle('hidden', !(si && esMovil && !cerrado));
  }

  window.addEventListener('beforeinstallprompt', (e) => {
    e.preventDefault();
    avisoInstalar = e;
    mostrarInstalar(true);
  });
  window.addEventListener('appinstalled', () => {
    avisoInstalar = null;
    mostrarInstalar(false);
    aviso('¡UniVoz quedó instalada! Búscala en tu pantalla de inicio.');
  });

  document.addEventListener('click', (e) => {
    if (e.target.closest('[data-pwa-cerrar-banner]')) {
      try { localStorage.setItem(CLAVE_BANNER, '1'); } catch (err) {}
      document.getElementById('pwa-banner').classList.add('hidden');
      return;
    }
    if (!e.target.closest('[data-pwa-instalar]')) return;
    e.preventDefault();
    const menu = e.target.closest('#logout-menu');
    if (menu) menu.classList.add('hidden');
    if (avisoInstalar) {
      avisoInstalar.prompt();
      avisoInstalar.userChoice.finally(() => { avisoInstalar = null; });
    } else if (esIOS) {
      const d = document.getElementById('dialogo-ios');
      if (d) d.showModal();
    } else {
      aviso('Abre el menú de tu navegador (⋮) y elige "Instalar app" o "Añadir a pantalla de inicio".');
    }
  });

  document.addEventListener('DOMContentLoaded', () => {
    // En iPhone no hay aviso automático: se ofrecen las instrucciones de Safari.
    mostrarInstalar(!instalada && esIOS);
    actualizarPush();
  });

  // ---------- Notificaciones push ----------
  function base64AUint8(base64) {
    const relleno = '='.repeat((4 - (base64.length % 4)) % 4);
    const crudo = atob((base64 + relleno).replace(/-/g, '+').replace(/_/g, '/'));
    return Uint8Array.from(crudo, (c) => c.charCodeAt(0));
  }

  function soportaPush() {
    // En iPhone las notificaciones solo funcionan con la app instalada (iOS 16.4+).
    return cfg.vapid && cfg.conSesion && !swFallo && 'serviceWorker' in navigator && 'PushManager' in window
      && 'Notification' in window && (!esIOS || instalada);
  }

  async function suscripcionActual() {
    const reg = await navigator.serviceWorker.ready;
    return reg.pushManager.getSubscription();
  }

  function avisoPushCerrado() {
    try { return Date.now() - Number(localStorage.getItem(CLAVE_AVISO_PUSH) || 0) < DIAS_AVISO_PUSH * 864e5; } catch (e) { return false; }
  }

  // Configuración → Notificaciones: qué pasa en ESTE dispositivo, en palabras
  function ponerEstado(texto, color) {
    todos('[data-pwa-push-estado]').forEach((p) => {
      p.textContent = texto;
      p.classList.remove('text-menta', 'text-coral', 'text-tinta-suave');
      p.classList.add(color);
    });
  }

  async function actualizarPush() {
    const botones = todos('[data-pwa-push]');
    const avisoPush = document.querySelector('[data-pwa-push-aviso]');
    const verAviso = (si) => { if (avisoPush) { avisoPush.classList.toggle('hidden', !si); avisoPush.classList.toggle('flex', si); } };
    if (!botones.length) return;
    if (!soportaPush()) {
      botones.forEach((b) => b.classList.add('hidden')); verAviso(false);
      ponerEstado(esIOS && !instalada
        ? 'En iPhone solo llegan con UniVoz instalada: en Safari toca compartir → “Añadir a pantalla de inicio” y ábrela desde ahí.'
        : 'Este navegador no permite notificaciones aquí. Abre UniVoz en Chrome (no dentro de WhatsApp o Instagram) o instálala como app.', 'text-tinta-suave');
      return;
    }
    let activa = false;
    try { activa = Boolean(await suscripcionActual()) && Notification.permission === 'granted'; } catch (e) {}
    const bloqueada = Notification.permission === 'denied';
    // Solo en pantallas con contenido (las que traen la bienvenida): no en el código de recuperación ni en trámites
    const bienvenida = document.querySelector('[data-pwa-push-bienvenida]');
    verAviso(!activa && !bloqueada && !avisoPushCerrado() && !!bienvenida && !bienvenida.open);
    ponerEstado(bloqueada ? 'Bloqueadas en el navegador: toca el interruptor y te decimos cómo desbloquearlas.'
      : activa ? 'Activadas en este dispositivo.' : 'Desactivadas en este dispositivo.',
    bloqueada ? 'text-coral' : activa ? 'text-menta' : 'text-tinta-suave');
    botones.forEach((b) => {
      b.classList.remove('hidden');
      b.setAttribute('aria-pressed', String(activa));
      if (b.getAttribute('role') === 'switch') b.setAttribute('aria-checked', String(activa));  // interruptor de Configuración
      const t = b.querySelector('[data-pwa-push-texto]');
      if (t) t.textContent = bloqueada ? 'Notificaciones bloqueadas' : activa ? 'Notificaciones activadas' : 'Activar notificaciones';
    });
  }

  // El servidor tiene que tener ESTE dispositivo a nombre de quien tiene la sesión AHORA. Si no:
  //  * al cambiar de cuenta en el mismo celular, los avisos seguían yendo a la cuenta anterior (¡y se veían
  //    aquí!) y la nueva no recibía ninguno, sin que saliera la tarjeta para activarlas;
  //  * si el servidor borró el registro, o el navegador lo renovó (sw.js pushsubscriptionchange), dejaban de llegar.
  // Se le recuerda al abrir UniVoz (una vez al día por cuenta y dispositivo; enseguida si algo cambió).
  // Si el permiso se dio desde los ajustes de Chrome (no con el botón), o al quitarlo y volverlo a dar ahí, el
  // navegador queda “Permitido” pero SIN registro: la persona cree tenerlas y no le llegaba nada. Se registra
  // sola, salvo que la haya apagado con el botón de UniVoz (CLAVE_APAGADO).
  const CLAVE_SINCRONIZADO = 'univoz:push-sincronizado';
  const CLAVE_APAGADO = 'univoz:push-apagado';
  const apagadoAMano = () => { try { return localStorage.getItem(CLAVE_APAGADO) === '1'; } catch (e) { return false; } };
  async function sincronizarPush() {
    if (!soportaPush() || Notification.permission !== 'granted') return;
    let sus = null;
    try { sus = await suscripcionActual(); } catch (e) { return; }
    if (!sus && !apagadoAMano()) {
      try {
        const reg = await navigator.serviceWorker.ready;
        sus = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: base64AUint8(cfg.vapid) });
      } catch (e) { return; }
      actualizarPush();
    }
    if (!sus) return;
    const marca = String((window.UNIVOZ && UNIVOZ.usuarioId) || '') + '|' + sus.endpoint;
    try {
      const v = JSON.parse(localStorage.getItem(CLAVE_SINCRONIZADO) || 'null');
      if (v && v.marca === marca && Date.now() - v.cuando < 864e5) return;
    } catch (e) {}
    try {
      await enviar('/push/suscribir/', sus.toJSON());
      try { localStorage.setItem(CLAVE_SINCRONIZADO, JSON.stringify({ marca: marca, cuando: Date.now() })); } catch (e) {}
    } catch (e) { /* sin conexión: la próxima vez */ }
  }
  window.UNIVOZ_PUSH = { olvidar: function () { try { localStorage.removeItem(CLAVE_SINCRONIZADO); } catch (e) {} } };

  async function enviar(url, cuerpo) {
    const r = await fetch(url, {
      method: 'POST', body: JSON.stringify(cuerpo),
      headers: { 'Content-Type': 'application/json', 'X-CSRFToken': window.csrfToken ? window.csrfToken() : '' },
    });
    if (!r.ok) throw new Error('servidor');
  }

  async function activarPush() {
    const permiso = await Notification.requestPermission();
    if (permiso !== 'granted') {
      // Lo eligió en el cuadro del navegador: se respeta, sin insistir
      aviso('Sin permiso no podemos avisarte. Si cambias de idea, actívalas en Configuración.', 'error');
      return;
    }
    const reg = await navigator.serviceWorker.ready;
    const sus = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: base64AUint8(cfg.vapid) });
    await enviar('/push/suscribir/', sus.toJSON());
    try { localStorage.removeItem(CLAVE_APAGADO); } catch (e) {}
    aviso('¡Listo! Te avisaremos de respuestas, likes y mensajes.');
  }

  // Bienvenida: una vez por dispositivo (y otra al abrir la app instalada, que es otro “sitio” para quien la usa),
  // solo si aún no decidió el permiso. Nunca encima de un chat abierto, de una llamada o de otra ventana.
  const CLAVE_BIENVENIDA = 'univoz:push-bienvenida' + (instalada ? ':app' : '');
  async function ofrecerBienvenida() {
    const d = document.querySelector('[data-pwa-push-bienvenida]');
    if (!d || !soportaPush() || Notification.permission !== 'default' || apagadoAMano()) return;
    try { if (localStorage.getItem(CLAVE_BIENVENIDA)) return; } catch (e) { return; }
    if (document.body.classList.contains('uv-chat-abierto') || document.querySelector('dialog[open]')
      || (window.UNIVOZ && UNIVOZ.enLlamada && UNIVOZ.enLlamada())) return;
    try { if (await suscripcionActual()) return; } catch (e) {}
    try { localStorage.setItem(CLAVE_BIENVENIDA, String(Date.now())); } catch (e) { return; }
    // “Ahora no” (o Escape): tampoco sale enseguida la tarjeta pequeña; vuelve a ofrecerse en 2 semanas
    d.addEventListener('close', () => {
      if (Notification.permission === 'default') { try { localStorage.setItem(CLAVE_AVISO_PUSH, String(Date.now())); } catch (e) {} }
      actualizarPush();
    }, { once: true });
    abrirSinScroll(d);
    actualizarPush();  // la tarjeta “Activa las notificaciones” no sale a la vez
  }

  // Mientras la ventana está abierta, los hilos de detrás no se mueven
  function abrirSinScroll(d) {
    const raiz = document.documentElement;
    const antes = raiz.style.overflow;
    raiz.style.overflow = 'hidden';
    d.addEventListener('close', () => { raiz.style.overflow = antes; }, { once: true });
    d.showModal();
  }

  // Bloqueadas: la página ya no puede volver a preguntar. Solo los pasos de ESTE dispositivo, sin leer la guía entera.
  function pasosDesbloquear() {
    const sitio = location.host;
    const android = /android/i.test(navigator.userAgent);
    if (esIOS) return ['Abre los <strong>Ajustes</strong> del iPhone y toca <strong>Notificaciones</strong>.',
      'Busca <strong>UniVoz</strong> en la lista.', 'Activa <strong>“Permitir notificaciones”</strong>.'];
    if (instalada && android) return ['Mantén apretado el <strong>icono de UniVoz</strong> en tu pantalla y toca <strong>“Información de la app”</strong> (ⓘ).',
      'Toca <strong>Notificaciones</strong> y actívalas.', 'Vuelve aquí y toca <strong>“Ya lo hice”</strong>.'];
    if (esMovil) return ['En Chrome, toca <strong>⋮</strong> (arriba a la derecha) → <strong>Configuración</strong> → <strong>Configuración de sitios</strong> → <strong>Notificaciones</strong>.',
      `Busca <strong>${sitio}</strong> y cámbialo a <strong>“Permitir”</strong>.`, 'Vuelve aquí y toca <strong>“Ya lo hice”</strong>.'];
    return [`Haz clic en el icono que está a la izquierda de <strong>${sitio}</strong>, arriba en la barra de direcciones.`,
      'En <strong>Notificaciones</strong>, elige <strong>“Permitir”</strong>.', 'Toca <strong>“Ya lo hice, recargar”</strong>.'];
  }
  function mostrarDesbloquear() {
    const d = document.querySelector('[data-pwa-push-desbloquear]');
    if (!d) { window.location.href = '/preguntas-frecuentes/#notificaciones'; return; }
    d.querySelector('[data-pwa-push-desbloquear-pasos]').innerHTML = pasosDesbloquear().map((p) => `<li>${p}</li>`).join('');
    if (!d.open) abrirSinScroll(d);
  }

  // Brave trae el servicio push de Google apagado: subscribe() falla sin decir por qué. Se le lleva a la guía.
  function falloAlActivar() {
    if (navigator.brave) {
      aviso('En Brave hay que activar “Usar los servicios de Google para mensajes push”. Te mostramos dónde.', 'error');
      setTimeout(() => { window.location.href = '/preguntas-frecuentes/#notificaciones'; }, 1800);
      return;
    }
    aviso('No se pudieron configurar las notificaciones. Inténtalo de nuevo.', 'error');
  }

  async function desactivarPush() {
    const sus = await suscripcionActual();
    if (sus) {
      await enviar('/push/desuscribir/', { endpoint: sus.endpoint }).catch(() => {});
      await sus.unsubscribe();
    }
    try { localStorage.setItem(CLAVE_APAGADO, '1'); } catch (e) {}
    aviso('Notificaciones desactivadas en este dispositivo.');
  }

  document.addEventListener('click', async (e) => {
    const bienvenida = e.target.closest('[data-pwa-push-bienvenida]');
    if (bienvenida && e.target.closest('[data-pwa-push-bienvenida-si]')) {
      bienvenida.close();
      try { await activarPush(); } catch (err) { falloAlActivar(); }
      actualizarPush();
      return;
    }
    if (bienvenida && e.target.closest('[data-pwa-push-bienvenida-no]')) {
      bienvenida.close();
      return;
    }
    const desbloquear = e.target.closest('[data-pwa-push-desbloquear]');
    if (desbloquear && e.target.closest('[data-pwa-push-desbloquear-listo]')) { window.location.reload(); return; }
    if (desbloquear && (e.target === desbloquear || e.target.closest('[data-pwa-push-desbloquear-cerrar]'))) { desbloquear.close(); return; }
    if (e.target.closest('[data-pwa-push-cerrar]')) {
      try { localStorage.setItem(CLAVE_AVISO_PUSH, String(Date.now())); } catch (err) {}
      actualizarPush();
      return;
    }
    const boton = e.target.closest('[data-pwa-push]');
    if (!boton) return;
    e.preventDefault();
    if (Notification.permission === 'denied') {
      mostrarDesbloquear();
      return;
    }
    boton.disabled = true;
    try {
      if (boton.getAttribute('aria-pressed') === 'true') await desactivarPush(); else await activarPush();
    } catch (err) {
      falloAlActivar();
    } finally {
      boton.disabled = false;
      actualizarPush();
    }
  });
})();
