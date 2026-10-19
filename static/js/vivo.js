/* vivo.js — tiempo real público (getVivo): websocket /ws/vivo/ con /vivo/ de respaldo.
   Antes iba escrito dentro de cada página (usuarios/templates/base.html); en un archivo aparte el
   navegador lo guarda en caché una sola vez. Se carga en el mismo punto que el script original. */
// Tiempo real del foro (hilos nuevos, comentarios, likes...):
// getVivo().channel(n).on('postgres_changes', {event, table}, fn).subscribe()
// Los eventos vienen de nuestro servidor (ver foro/vivo.py) y solo traen ids públicos. Llegan al
// instante por websocket (/ws/vivo/); si no conecta (red que lo bloquea, servidor reiniciando…),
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
    document.addEventListener('visibilitychange', function () {
      if (document.hidden) return;
      consultar();
      conectar();  // el celular pudo cerrar la conexión mientras estaba en segundo plano
    });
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
