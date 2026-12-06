/* estado.js — estado privado: campanita, mensajes y moderación (websocket /ws/privado/ con /estado/ de respaldo) y “en línea”.
   Antes iba escrito dentro de cada página (usuarios/templates/base.html); en un archivo aparte el
   navegador lo guarda en caché una sola vez. Se carga en el mismo punto que el script original. */
// Estado privado (notificaciones, mensajes) consultado a Django con la sesión del usuario.
// Nunca se emiten por /vivo/: allí todo es público.
// Al instante: el websocket privado (/ws/privado/) avisa “cambió algo tuyo” y se consulta en el
// momento (por él no viaja ningún dato). Sin websocket, se consulta cada `intervalo`.
// Una página puede acelerar ese intervalo con window.UNIVOZ_INTERVALO_ESTADO (ms) y escuchar
// el evento 'univoz:estado' en document.
(function () {
  const intervalo = window.UNIVOZ_INTERVALO_ESTADO || 20000;
  const INTERVALO_CON_SOCKET = 60000;  // con websocket: solo por si se perdió algún aviso
  const ESPERAS = [1000, 2000, 5000, 10000, 30000];
  let enCurso = false, otraVez = false, ultimaConsulta = 0, pronto = null;
  let socket = null, socketAbierto = false, intentos = 0, algunaVez = false;

  function pintarBadge(idBadge, idContador, total) {
    const badge = document.getElementById(idBadge);
    if (badge) badge.classList.toggle('hidden', !total);
    const contador = idContador && document.getElementById(idContador);
    if (contador) contador.innerText = total;
  }

  function panelNotificacionesAbierto() {
    const panel = document.getElementById('notificaciones-panel');
    return panel && !panel.classList.contains('translate-x-full');
  }

  async function consultar() {
    if (document.hidden) return;
    if (enCurso) { otraVez = true; return; }
    enCurso = true;
    ultimaConsulta = Date.now();
    try {
      const res = await fetch(UNIVOZ.estadoUrl, { headers: { 'X-Requested-With': 'XMLHttpRequest' }, cache: 'no-store' });
      if (!res.ok) return;
      const estado = await res.json();

      if (estado.notificaciones && panelNotificacionesAbierto() && window.htmx) {
        // La vista marca como leídas las que muestra.
        htmx.ajax('GET', UNIVOZ.notificacionesUrl, { target: '#notificaciones-lista' });
        estado.notificaciones = 0;
      }
      pintarBadge('badge-notif-desktop', 'badge-notif-desktop-count', estado.notificaciones);
      pintarBadge('badge-notif-mobile', null, estado.notificaciones);
      pintarBadge('badge-mensajes-desktop', 'badge-mensajes-desktop-count', estado.mensajes);
      pintarBadge('badge-mensajes-mobile', null, estado.mensajes);
      pintarBadge('badge-juegos-desktop', null, estado.juegos);
      pintarBadge('badge-juegos-mobile', null, estado.juegos);
      if ('moderacion_pendientes' in estado) pintarBadge('badge-moderacion', 'badge-moderacion', estado.moderacion_pendientes);

      document.dispatchEvent(new CustomEvent('univoz:estado', { detail: estado }));
    } catch (e) {
      // sin conexión: se reintenta en el siguiente ciclo
    } finally {
      enCurso = false;
      if (otraVez) { otraVez = false; consultar(); }
    }
  }

  function conectar() {
    if (!('WebSocket' in window) || socket) return;
    if (!algunaVez && intentos >= 3) return;  // servidor sin websockets (p. ej. el de desarrollo)
    try {
      socket = new WebSocket((location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host + '/ws/privado/');
    } catch (_) { socket = null; intentos = 3; return; }  // el navegador no lo permite: se queda con las consultas
    socket.onopen = function () {
      socketAbierto = true; algunaVez = true; intentos = 0; consultar();
      document.dispatchEvent(new CustomEvent('univoz:conectado'));  // p. ej. llamadas.js manda su latido ya
    };
    socket.onmessage = function (e) {
      if (e.data === 'estado') {
        // Varios avisos seguidos (p. ej. 3 mensajes) → una sola consulta.
        clearTimeout(pronto);
        pronto = setTimeout(consultar, 100);
        return;
      }
      let datos = null;
      try { datos = JSON.parse(e.data); } catch (_) { return; }
      if (datos && datos.t === 'escribiendo') {
        document.dispatchEvent(new CustomEvent('univoz:escribiendo', { detail: { de: datos.de, grupo: datos.grupo || null } }));
      } else if (datos && datos.t === 'presencia') {
        document.dispatchEvent(new CustomEvent('univoz:presencia', { detail: datos }));
      } else if (datos && datos.t === 'juego') {
        document.dispatchEvent(new CustomEvent('univoz:juego', { detail: datos }));  // static/js/juegos.js
      } else if (datos && datos.t === 'llamada') {
        document.dispatchEvent(new CustomEvent('univoz:llamada', { detail: datos }));  // llamadas.js
      }
    };
    socket.onclose = function () {
      socket = null; socketAbierto = false;
      // En una llamada se reconecta enseguida y aunque la pantalla esté apagada (celular en la oreja):
      // si el servidor se reinició, la voz sigue (no pasa por él), pero los latidos y el “colgó” sí.
      const llamando = function () { return !!(window.UNIVOZ.enLlamada && UNIVOZ.enLlamada()); };
      const espera = llamando() ? 2000 : ESPERAS[Math.min(intentos, ESPERAS.length - 1)] * (0.75 + Math.random() / 2);
      intentos++;
      setTimeout(function () { if (!document.hidden || llamando()) conectar(); }, espera);
    };
  }

  // “En línea”: mientras la página está a la vista, avisa cada 20 s (ver usuarios/presencia.py).
  function enviar(datos) {
    if (socketAbierto) { try { socket.send(JSON.stringify(datos)); } catch (_) {} }
  }
  setInterval(function () { if (!document.hidden) enviar({ t: 'latido' }); }, 20000);

  setInterval(function () {
    if (!socketAbierto || Date.now() - ultimaConsulta >= INTERVALO_CON_SOCKET) consultar();
  }, intervalo);
  document.addEventListener('visibilitychange', function () {
    if (document.hidden) { cerrarSiOculto(); return; }
    consultar();
    conectar();
    enviar({ t: 'latido' });
  });
  // Un teléfono dormido (o una pestaña que el navegador congela) deja de contestar y Heroku acaba cortando
  // el websocket como “H15 Idle connection” (lo cuenta como error crítico). Se cierra antes, limpiamente:
  //  * celular: en cuanto UniVoz pasa a segundo plano (esperar no sirve: Android congela la página casi
  //    al instante y ningún temporizador llega a ejecutarse). Las llamadas que entran llegan por push.
  //  * computadora: solo cuando el navegador congela la pestaña (“freeze”); una pestaña de fondo normal
  //    sigue conectada para que suene si te llaman. Al volver (“resume”) se reconecta.
  // Durante una llamada nunca se cierra. Al volver a UniVoz se reconecta y se pone al día.
  function cerrarAhora() {
    if (!socket || (window.UNIVOZ.enLlamada && UNIVOZ.enLlamada())) return;
    // Se olvida ya (sin esperar a su “onclose”, que tras una pestaña congelada llega tarde): así, al volver,
    // conectar() abre una nueva en el acto. Cerrada a propósito: no se intenta reconectar sola.
    const viejo = socket;
    socket = null; socketAbierto = false;
    viejo.onclose = null;
    try { viejo.close(1000); } catch (_) {}
  }
  function cerrarSiOculto() {
    if (window.matchMedia && matchMedia('(pointer: coarse)').matches) cerrarAhora();
  }
  document.addEventListener('freeze', cerrarAhora);
  // Safari (iPhone/iPad) guarda la página en memoria al irte a otra y te la devuelve tal cual con «atrás», pero
  // con el websocket cortado. Chrome no guarda las páginas con websocket, por eso solo pasaba en iPhone. Se
  // cierra limpio al irse y, al volver, se reconecta y se pone al día enseguida (no al minuto).
  window.addEventListener('pagehide', function (e) { if (e.persisted) cerrarAhora(); });
  window.addEventListener('pageshow', function (e) {
    if (!e.persisted) return;
    if (socket && socket.readyState !== WebSocket.OPEN) { socket.onclose = null; socket = null; socketAbierto = false; }
    consultar(); conectar(); enviar({ t: 'latido' });
  });
  document.addEventListener('resume', function () {
    const movil = window.matchMedia && matchMedia('(pointer: coarse)').matches;
    if (!document.hidden) { consultar(); conectar(); } else if (!movil) conectar();  // pestaña de fondo en la PC: que suene si te llaman
  });
  document.addEventListener('DOMContentLoaded', function () { consultar(); conectar(); });
  window.UNIVOZ.modoPrivado = function () { return socketAbierto ? 'websocket' : 'consultas'; };
  window.UNIVOZ.enviarPrivado = enviar;  // p. ej. “escribiendo...” desde el chat
})();
