/* vivo.js — tiempo real público (getVivo): websocket /ws/vivo/ con /vivo/ de respaldo.
   Antes iba escrito dentro de cada página (usuarios/templates/base.html); en un archivo aparte el
   navegador lo guarda en caché una sola vez. Se carga en el mismo punto que el script original. */
// Tiempo real del foro (hilos nuevos, comentarios, likes...):
// getVivo().channel(n).on('postgres_changes', {event, table}, fn).subscribe()
// Los eventos vienen de nuestro servidor (ver foro/vivo.py) y solo traen ids públicos. Llegan al
// instante por websocket (/ws/vivo/); si no conecta (red que lo bloquea, servidor reiniciando...),
// se consulta /vivo/ cada 4 s como antes. Cada evento lleva un número (seq): así, al reconectar,
// se piden los que faltaron y ninguno se aplica dos veces.
window.getVivo = function () {
  if (window._clienteVivo) return window._clienteVivo;
  const oyentes = [];
  const INTERVALO = 4000;              // sin websocket
  const INTERVALO_CON_SOCKET = 30000;  // con websocket: solo por si se perdió algo
  const ESPERAS = [1000, 2000, 5000, 10000, 30000];
  let desde = null;
  let temporizador = null;
  let enCurso = false;
  let socket = null, socketAbierto = false, intentos = 0, alguna_vez = false, ultimaConsulta = 0;
  let otraVez = false;  // llegó algo mientras se consultaba: repetir al terminar
  const vistos = new Set();

  function repartir(evento) {
    if (evento.seq != null) {
      if (vistos.has(evento.seq)) return;
      vistos.add(evento.seq);
      if (vistos.size > 1000) vistos.delete(vistos.values().next().value);
    }
    oyentes.forEach(function (o) {
      if (o.tabla !== evento.table) return;
      if (o.evento !== '*' && o.evento !== evento.eventType) return;
      try { o.fn({ eventType: evento.eventType, table: evento.table, new: evento.new || {}, old: evento.old || {} }); }
      catch (e) { console.error(e); }
    });
  }

  async function consultar() {
    if (document.hidden) return;
    if (enCurso) { otraVez = true; return; }
    enCurso = true;
    ultimaConsulta = Date.now();
    try {
      const url = UNIVOZ.vivoUrl + (desde === null ? '' : '?desde=' + desde);
      const res = await fetch(url, { cache: 'no-store' });
      if (!res.ok) return;
      const datos = await res.json();
      if (desde !== null && datos.ultimo < desde) vistos.clear();  // el contador volvió a empezar
      else if (desde !== null) (datos.eventos || []).forEach(repartir);
      desde = datos.ultimo;
    } catch (e) {
      // sin conexión: se reintenta en el siguiente ciclo
    } finally {
      enCurso = false;
      if (otraVez) { otraVez = false; consultar(); }
    }
  }

  function alLlegar(e) {
    let evento;
    try { evento = JSON.parse(e.data); } catch (_) { return; }
    if (desde === null) { consultar(); return; }  // aún no sabemos desde dónde: la consulta lo traerá
    if (evento.seq > desde + 1) { repartir(evento); consultar(); return; }  // faltó alguno: ponerse al día
    repartir(evento);
    desde = Math.max(desde, evento.seq);
  }

  function conectar() {
    if (!('WebSocket' in window) || socket) return;
    // Si nunca llegó a conectar (p. ej. el servidor de desarrollo no tiene websockets), no insiste.
    if (!alguna_vez && intentos >= 3) return;
    try {
      socket = new WebSocket((location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host + '/ws/vivo/');
    } catch (_) { socket = null; intentos = 3; return; }  // el navegador no lo permite: se queda con las consultas
    socket.onopen = function () { socketAbierto = true; alguna_vez = true; intentos = 0; consultar(); };
    socket.onmessage = alLlegar;
    socket.onclose = function () {
      socket = null; socketAbierto = false;
      const espera = ESPERAS[Math.min(intentos, ESPERAS.length - 1)] * (0.75 + Math.random() / 2);
      intentos++;
      setTimeout(function () { if (!document.hidden) conectar(); }, espera);
    };
  }

  function arrancar() {
    if (temporizador) return;
    consultar();
    conectar();
    temporizador = setInterval(function () {
      if (!socketAbierto || Date.now() - ultimaConsulta >= INTERVALO_CON_SOCKET) consultar();
    }, INTERVALO);
    // Se cierra limpiamente (si no, Heroku la corta como “H15 Idle connection”): en el celular en cuanto
    // UniVoz pasa a segundo plano; en la computadora solo si el navegador congela la pestaña. Al volver se
    // reconecta y pide lo que se perdió (desde). Igual que en estado.js.
    const cerrarAhora = function () {
      if (!socket) return;
      const viejo = socket;  // se olvida ya: al volver, conectar() abre una nueva sin esperar a su “onclose”
      socket = null; socketAbierto = false;
      viejo.onclose = null;
      try { viejo.close(1000); } catch (_) {}
    };
    document.addEventListener('visibilitychange', function () {
      if (document.hidden) {
        if (window.matchMedia && matchMedia('(pointer: coarse)').matches) cerrarAhora();
        return;
      }
      consultar();
      conectar();  // el celular pudo cerrar la conexión mientras estaba en segundo plano
    });
    document.addEventListener('freeze', cerrarAhora);
    // Safari guarda la página al irte y la devuelve con «atrás» sin websocket (ver estado.js): al volver, reconectar
    // y pedir lo que pasó mientras tanto.
    window.addEventListener('pagehide', function (e) { if (e.persisted) cerrarAhora(); });
    window.addEventListener('pageshow', function (e) {
      if (!e.persisted) return;
      if (socket && socket.readyState !== WebSocket.OPEN) { socket.onclose = null; socket = null; socketAbierto = false; }
      consultar(); conectar();
    });
    document.addEventListener('resume', function () { if (!document.hidden) { consultar(); conectar(); } });
  }

  // Encuestas en vivo: cuando alguien vota, se vuelve a pedir esa encuesta (con el voto de quien mira).
  const pendientesEncuesta = {};
  oyentes.push({ tabla: 'foro_encuesta', evento: '*', fn: function (cambio) {
    const hiloId = cambio.new.hilo_id;
    if (!document.getElementById('encuesta-' + hiloId) || pendientesEncuesta[hiloId]) return;
    pendientesEncuesta[hiloId] = setTimeout(async function () {
      delete pendientesEncuesta[hiloId];
      const actual = document.getElementById('encuesta-' + hiloId);
      if (!actual || actual.querySelector('[disabled]')) return;  // mientras votas tú, manda tu respuesta
      try {
        const res = await fetch('/hilo/' + hiloId + '/encuesta/', { cache: 'no-store' });
        if (res.ok) actual.outerHTML = await res.text();
      } catch (e) { /* sin conexión: llegará con el siguiente voto */ }
    }, 300);
  } });

  // Ediciones y borrados de cualquiera, en todas las páginas: la tarjeta editada se vuelve a pedir; la
  // borrada u ocultada por moderación desaparece. En la página de detalle se refresca o se avisa.
  const VISTAS = {
    foro_hilo: { tarjeta: 'hilo-card-', url: '/hilo/ID/tarjeta/', detalle: 'data-vivo-hilo', aviso: 'Esta publicación ya no está disponible.', volver: '/', texto: 'Volver al tablón' },
    foro_sugerencia: { tarjeta: 'sugerencia-', url: '/sugerencia/ID/tarjeta/', detalle: 'data-vivo-sugerencia', aviso: 'Esta idea ya no está disponible.', volver: '/sugerencias/', texto: 'Volver al buzón' },
    foro_respuesta: { tarjeta: 'respuesta-', url: '/respuesta/ID/tarjeta/', detalle: 'data-vivo-respuesta', aviso: 'Este comentario ya no está disponible.', volver: '/', texto: 'Volver al tablón' },
  };
  const pendientesCambio = {};

  function avisarRetirado(vista) {
    const contenido = document.getElementById('contenido-app');
    if (!contenido) return;
    contenido.innerHTML = '<div class="mx-auto mt-10 max-w-md"><div class="uv-card p-8 text-center">' +
      '<p class="uv-titulo text-2xl">' + vista.aviso + '</p>' +
      '<p class="mt-2 text-sm font-semibold text-tinta-suave">Su autor la borró o el equipo de moderación la retiró.</p>' +
      '<a href="' + vista.volver + '" class="uv-btn uv-btn-tinta mt-5">' + vista.texto + '</a></div></div>';
  }

  function quitar(tabla, fila) {
    const vista = VISTAS[tabla];
    const tarjeta = document.getElementById(vista.tarjeta + fila.id);
    if (tarjeta) {
      tarjeta.remove();
      // Un comentario de primer nivel menos en la página del hilo
      const total = tabla === 'foro_respuesta' && fila.respuesta_padre_id == null && document.getElementById('contador-respuestas-total');
      if (total) total.textContent = Math.max(0, (parseInt(total.textContent, 10) || 0) - 1);
    }
    if (document.querySelector('[' + vista.detalle + '="' + fila.id + '"]')) avisarRetirado(vista);
  }

  // Cambia la tarjeta vieja por la nueva sin parpadeo: sin la animación de entrada y reusando las fotos que
  // ya estaban cargadas (misma dirección), para que Safari no las vuelva a pintar en blanco.
  function cambiarSinParpadeo(vieja, nueva) {
    nueva.classList.remove('uv-entrada');
    const fotos = {};
    vieja.querySelectorAll('img').forEach(function (img) { (fotos[img.src] = fotos[img.src] || []).push(img); });
    nueva.querySelectorAll('img').forEach(function (img) {
      const antes = (fotos[img.src] || []).shift();
      if (!antes) return;
      for (const a of img.attributes) if (antes.getAttribute(a.name) !== a.value) antes.setAttribute(a.name, a.value);
      img.replaceWith(antes);
    });
    vieja.replaceWith(nueva);
    if (window.htmx) htmx.process(nueva);
  }

  // Si alguien está escribiendo en esa tarjeta (editando su comentario), no se le pisa el texto
  function seEstaEditando(elemento) { return !!(elemento && elemento.querySelector('form[data-editando]')); }

  async function refrescar(tabla, fila) {
    const vista = VISTAS[tabla];
    const tarjeta = document.getElementById(vista.tarjeta + fila.id);
    const detalle = document.querySelector('[' + vista.detalle + '="' + fila.id + '"]');
    try {
      if (tarjeta && vista.url) {
        const res = await fetch(vista.url.replace('ID', fila.id), { cache: 'no-store' });
        if (res.status === 404) { quitar(tabla, fila); return; }  // ya no la puedes ver (bloqueo, oculta...)
        if (res.ok) {
          const tmp = document.createElement('div');
          tmp.innerHTML = (await res.text()).trim();
          const nueva = tmp.firstElementChild;
          if (nueva && tarjeta.isConnected && !seEstaEditando(tarjeta)) cambiarSinParpadeo(tarjeta, nueva);
        }
      }
      if (detalle) {
        const res = await fetch(location.href, { cache: 'no-store' });
        if (res.status === 404) { avisarRetirado(vista); return; }
        if (!res.ok) return;
        const doc = new DOMParser().parseFromString(await res.text(), 'text/html');
        const nueva = doc.querySelector('[' + vista.detalle + '="' + fila.id + '"]');
        if (nueva && detalle.isConnected && !seEstaEditando(detalle)) cambiarSinParpadeo(detalle, nueva);
      }
    } catch (e) { /* sin conexión: se verá al recargar */ }
  }

  Object.keys(VISTAS).forEach(function (tabla) {
    oyentes.push({ tabla: tabla, evento: '*', fn: function (cambio) {
      if (cambio.eventType === 'INSERT') return;
      const fila = cambio.eventType === 'DELETE' ? cambio.old : cambio.new;
      if (!fila || fila.id == null) return;
      if (cambio.eventType === 'DELETE' || fila.activo === false) { quitar(tabla, fila); return; }
      const clave = tabla + fila.id;
      clearTimeout(pendientesCambio[clave]);  // varios cambios seguidos: se pide una sola vez
      pendientesCambio[clave] = setTimeout(function () { delete pendientesCambio[clave]; refrescar(tabla, fila); }, 300);
    } });
  });

  window._clienteVivo = {
    modo: function () { return socketAbierto ? 'websocket' : 'consultas'; },  // para revisar desde la consola
    channel: function () {
      const canal = {
        on: function (_tipo, filtro, fn) {
          oyentes.push({ tabla: filtro.table, evento: filtro.event || '*', fn: fn });
          return canal;
        },
        subscribe: function () { arrancar(); return canal; },
      };
      return canal;
    },
  };
  return window._clienteVivo;
};
