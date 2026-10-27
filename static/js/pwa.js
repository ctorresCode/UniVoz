// UniVoz como app: registra el service worker, ofrece "Instalar app" (Android/PC: el aviso del
// navegador; iPhone: instrucciones de Safari) y activa las notificaciones push.
//
//   [data-pwa-instalar]   botones que instalan la app (ocultos si no se puede o ya está instalada)
//   [data-pwa-push]       botón que activa / desactiva las notificaciones (texto en [data-pwa-push-texto])
//   [data-pwa-push-aviso] tarjeta «Activa las notificaciones» (sin ellas no llegan las llamadas con UniVoz
//                         cerrada); sale si este dispositivo puede y aún no las tiene; «Ahora no» la calla 14 días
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
  if ('serviceWorker' in navigator) {
    window.addEventListener('load', () => {
      navigator.serviceWorker.register('/sw.js', { scope: '/' }).then((reg) => {
        const buscarVersion = () => { reg.update().catch(() => {}); };
        document.addEventListener('visibilitychange', () => { if (!document.hidden) buscarVersion(); });
        setInterval(buscarVersion, 30 * 60 * 1000);
        return actualizarPush().then(sincronizarPush);
      }).catch(() => {});
    });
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
    return cfg.vapid && cfg.conSesion && 'serviceWorker' in navigator && 'PushManager' in window
      && 'Notification' in window && (!esIOS || instalada);
  }

  async function suscripcionActual() {
    const reg = await navigator.serviceWorker.ready;
    return reg.pushManager.getSubscription();
  }

  function avisoPushCerrado() {
    try { return Date.now() - Number(localStorage.getItem(CLAVE_AVISO_PUSH) || 0) < DIAS_AVISO_PUSH * 864e5; } catch (e) { return false; }
  }

  async function actualizarPush() {
    const botones = todos('[data-pwa-push]');
    const avisoPush = document.querySelector('[data-pwa-push-aviso]');
    const verAviso = (si) => { if (avisoPush) { avisoPush.classList.toggle('hidden', !si); avisoPush.classList.toggle('flex', si); } };
    if (!botones.length) return;
    if (!soportaPush()) { botones.forEach((b) => b.classList.add('hidden')); verAviso(false); return; }
    let activa = false;
    try { activa = Boolean(await suscripcionActual()) && Notification.permission === 'granted'; } catch (e) {}
    const bloqueada = Notification.permission === 'denied';
    verAviso(!activa && !bloqueada && !avisoPushCerrado());
    botones.forEach((b) => {
      b.classList.remove('hidden');
      b.setAttribute('aria-pressed', String(activa));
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
  // navegador queda «Permitido» pero SIN registro: la persona cree tenerlas y no le llegaba nada. Se registra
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
      aviso('Sin permiso no podemos avisarte. Puedes activarlo en los ajustes del navegador.', 'error');
      return;
    }
    const reg = await navigator.serviceWorker.ready;
    const sus = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: base64AUint8(cfg.vapid) });
    await enviar('/push/suscribir/', sus.toJSON());
    try { localStorage.removeItem(CLAVE_APAGADO); } catch (e) {}
    aviso('¡Listo! Te avisaremos de respuestas, likes y mensajes.');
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
    if (e.target.closest('[data-pwa-push-cerrar]')) {
      try { localStorage.setItem(CLAVE_AVISO_PUSH, String(Date.now())); } catch (err) {}
      actualizarPush();
      return;
    }
    const boton = e.target.closest('[data-pwa-push]');
    if (!boton) return;
    e.preventDefault();
    if (Notification.permission === 'denied') {
      aviso('Las bloqueaste en el navegador: actívalas en los ajustes del sitio (candado junto a la dirección).', 'error');
      return;
    }
    boton.disabled = true;
    try {
      if (boton.getAttribute('aria-pressed') === 'true') await desactivarPush(); else await activarPush();
    } catch (err) {
      aviso('No se pudieron configurar las notificaciones. Inténtalo de nuevo.', 'error');
    } finally {
      boton.disabled = false;
      actualizarPush();
    }
  });
})();
