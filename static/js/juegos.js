/* juegos.js — una partida de 0 mata 0 en vivo (juegos/templates/juegos/partida.html).
   El servidor manda (juegos/servicio.py): aquí solo se pinta su estado, con animaciones, sonidos y stickers.
   Cambios al instante por el websocket privado ({t:'juego', id, v} → evento 'univoz:juego' de estado.js);
   sin websocket, se consulta cada pocos segundos. Al acabarse el reloj se consulta: el servidor juega por ti. */
(function () {
  const raiz = document.getElementById('jg');
  if (!raiz) return;
  const $ = (id) => document.getElementById(id);
  const ID = +raiz.dataset.id;
  const URL_ESTADO = raiz.dataset.estadoUrl, URL_ACCION = raiz.dataset.accionUrl;
  const IMG = { x: raiz.dataset.x, o: raiz.dataset.o };
  const LINEAS = [[0, 1, 2], [3, 4, 5], [6, 7, 8], [0, 3, 6], [1, 4, 7], [2, 5, 8], [0, 4, 8], [2, 4, 6]];
  const casillas = Array.from(document.querySelectorAll('.jg-casilla'));
  const stickerSrc = {};
  document.querySelectorAll('#jg-stickers button').forEach((b) => { stickerSrc[b.dataset.k] = b.querySelector('img').src; });

  let E = JSON.parse($('jg-inicial').textContent);  // estado actual (del servidor)
  let vistos = { yo: E.stickers.yo.n, otro: E.stickers.otro.n };
  let limite = 0, ultimoTic = 0, reloj = null, pidiendo = false, otraVez = false, enviando = false;

  // ───────── Sonidos (generados, sin archivos) ─────────
  let audio = null;
  let sonido = true;
  try { sonido = localStorage.getItem('univoz:juegos-sonido') !== 'no'; } catch (e) {}
  function pintarSonido() {
    $('jg-sonido').innerHTML = sonido
      ? '<svg class="h-4 w-4" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M15 8a5 5 0 0 1 0 8 M17.7 5a9 9 0 0 1 0 14 M6 15h-2a1 1 0 0 1 -1 -1v-4a1 1 0 0 1 1 -1h2l3.5 -4.5a.8 .8 0 0 1 1.5 .5v14a.8 .8 0 0 1 -1.5 .5l-3.5 -4.5"/></svg>'
      : '<svg class="h-4 w-4" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M15 8a5 5 0 0 1 1.912 4.934m-1.377 2.602a5 5 0 0 1 -.535 .464 M17.7 5a9 9 0 0 1 2.362 11.086m-1.676 2.299a9 9 0 0 1 -.686 .615 M9.069 5.054l.431 -.554a.8 .8 0 0 1 1.5 .5v2m0 4v8a.8 .8 0 0 1 -1.5 .5l-3.5 -4.5h-2a1 1 0 0 1 -1 -1v-4a1 1 0 0 1 1 -1h2l1.294 -1.664 M3 3l18 18"/></svg>';
    $('jg-sonido').setAttribute('aria-pressed', sonido ? 'true' : 'false');
  }
  $('jg-sonido').addEventListener('click', () => {
    sonido = !sonido;
    try { localStorage.setItem('univoz:juegos-sonido', sonido ? 'si' : 'no'); } catch (e) {}
    pintarSonido();
  });
  pintarSonido();
  function nota(f, t0, dur, tipo = 'sine', vol = .18, f2 = null) {
    if (!sonido) return;
    try {
      audio = audio || new (window.AudioContext || window.webkitAudioContext)();
      if (audio.state === 'suspended') audio.resume();
      const o = audio.createOscillator(), g = audio.createGain(), t = audio.currentTime + t0;
      o.type = tipo; o.frequency.setValueAtTime(f, t); if (f2) o.frequency.exponentialRampToValueAtTime(f2, t + dur);
      g.gain.setValueAtTime(.0001, t); g.gain.exponentialRampToValueAtTime(vol, t + .012); g.gain.exponentialRampToValueAtTime(.0001, t + dur);
      o.connect(g).connect(audio.destination); o.start(t); o.stop(t + dur + .02);
    } catch (e) {}
  }
  const SON = {
    mia: () => { nota(520, 0, .12, 'triangle', .22, 880); nota(1040, .05, .08, 'sine', .08); },
    suya: () => nota(420, 0, .14, 'triangle', .18, 620),
    tic: () => nota(1300, 0, .035, 'square', .04),
    gana: () => [523, 659, 784, 1047, 1319].forEach((f, i) => nota(f, i * .09, .22, 'triangle', .2)),
    pierde: () => { nota(392, 0, .25, 'triangle', .18, 330); nota(330, .22, .35, 'triangle', .16, 220); },
    empate: () => { nota(523, 0, .15, 'triangle', .16); nota(523, .17, .2, 'triangle', .16); },
    sticker: () => { nota(300, 0, .18, 'sine', .2, 760); nota(900, .1, .08, 'sine', .07); },
    turno: () => { nota(660, 0, .09, 'sine', .12); nota(880, .09, .12, 'sine', .12); },
  };
  const vibrar = (p) => { try { navigator.vibrate && navigator.vibrate(p); } catch (e) {} };

  // ───────── Confeti ─────────
  const lienzo = $('jg-confeti'), cx = lienzo.getContext('2d');
  let piezas = [], animando = false;
  function confeti() {
    const suave = matchMedia('(prefers-reduced-motion: reduce)').matches;  // animaciones apagadas: menos papelitos
    lienzo.width = innerWidth * devicePixelRatio; lienzo.height = innerHeight * devicePixelRatio;
    const colores = ['#ffd23f', '#1f5bff', '#ff5a4e', '#20c88c', '#8f7cff', '#3cb4ff'];
    for (let i = 0; i < (suave ? 45 : 140); i++) piezas.push({ x: innerWidth / 2 + (Math.random() - .5) * 120, y: innerHeight * .45, vx: (Math.random() - .5) * 16, vy: -Math.random() * 16 - 6,
      r: Math.random() * 6.28, vr: (Math.random() - .5) * .4, w: 7 + Math.random() * 6, h: 10 + Math.random() * 8, c: colores[i % 6], vida: 0 });
    if (!animando) { animando = true; requestAnimationFrame(cuadro); }
  }
  function cuadro() {
    const d = devicePixelRatio; cx.setTransform(d, 0, 0, d, 0, 0); cx.clearRect(0, 0, innerWidth, innerHeight);
    piezas = piezas.filter((p) => p.y < innerHeight + 40 && p.vida < 260);
    for (const p of piezas) {
      p.vida++; p.vy += .42; p.vx *= .985; p.x += p.vx; p.y += p.vy; p.r += p.vr;
      cx.save(); cx.translate(p.x, p.y); cx.rotate(p.r); cx.fillStyle = p.c; cx.strokeStyle = '#0f1b3d'; cx.lineWidth = 1.5;
      cx.beginPath(); if (cx.roundRect) cx.roundRect(-p.w / 2, -p.h / 2, p.w, p.h, 2); else cx.rect(-p.w / 2, -p.h / 2, p.w, p.h); cx.fill(); cx.stroke(); cx.restore();
    }
    if (piezas.length) requestAnimationFrame(cuadro); else { animando = false; cx.clearRect(0, 0, innerWidth, innerHeight); }
  }

  // ───────── Avisos y servidor ─────────
  function avisar(texto) {
    if (window.mostrarToast) { window.mostrarToast(texto); return; }
    document.querySelector('.jg-toast')?.remove();
    const a = document.createElement('div'); a.className = 'jg-toast'; a.textContent = texto; document.body.appendChild(a);
    setTimeout(() => a.remove(), 2400);
  }
  function enviar(que, datos = {}) {
    const cuerpo = new FormData();
    Object.entries(datos).forEach(([k, v]) => cuerpo.append(k, v));
    return fetch(URL_ACCION + que + '/', { method: 'POST', body: cuerpo, headers: { 'X-CSRFToken': window.csrfToken ? csrfToken() : '', 'X-Requested-With': 'fetch' } })
      .then((r) => r.json().then((j) => ({ ok: r.ok, j })))
      .then(({ ok, j }) => {
        if (j.ir) { location.href = j.ir; return; }
        if (!ok && j.error) avisar(j.error);
        if (j.id) aplicar(j);
      })
      .catch(() => { avisar('Sin conexión. Reintenta.'); consultar(); });
  }
  function consultar() {
    if (pidiendo) { otraVez = true; return; }
    pidiendo = true;
    fetch(URL_ESTADO, { headers: { 'X-Requested-With': 'fetch' }, cache: 'no-store' })
      .then((r) => (r.ok ? r.json() : null)).then((j) => { if (j) aplicar(j); })
      .catch(() => {})
      .finally(() => { pidiendo = false; if (otraVez) { otraVez = false; consultar(); } });
  }

  // ───────── Pintar ─────────
  const ficha = (m, animar) => `<img src="${IMG[m]}" alt="${m.toUpperCase()}" class="jg-ficha${animar ? ' jg-pon' : ''}" draggable="false">`;
  function pintarTablero(anterior) {
    const juego = E.estado === 'jugando' || E.estado === 'terminada';
    $('jg-caja').hidden = !juego;
    $('jg-stickers').hidden = !juego;
    casillas.forEach((c, i) => {
      const m = E.tablero[i];
      const antes = anterior ? anterior.tablero[i] : m;
      if (m === '.') { c.classList.remove('llena'); c.innerHTML = `<span class="jg-fantasma">${ficha(E.mia, false)}</span>`; }
      else if (antes !== m || !c.classList.contains('llena')) {
        c.classList.add('llena'); c.innerHTML = ficha(m, antes !== m);
        if (antes !== m && anterior) (m === E.mia ? (SON.mia(), vibrar(15)) : SON.suya());
      }
      c.classList.toggle('gana', E.linea.includes(i));
      c.disabled = !(E.te_toca && m === '.');
    });
    $('jg-tablero').classList.toggle('mio', E.te_toca);
    $('jg-tablero').classList.toggle('suyo', E.estado === 'jugando' && !E.te_toca);
    const linea = $('jg-linea');
    if (E.linea.length === 3) {
      if (!linea.innerHTML) {
        const centro = (k) => [((k % 3) + .5) * 100, (Math.floor(k / 3) + .5) * 100];
        const [a, b] = [centro(E.linea[0]), centro(E.linea[2])];
        const dx = (b[0] - a[0]) * .12, dy = (b[1] - a[1]) * .12;
        const l = `x1="${a[0] - dx}" y1="${a[1] - dy}" x2="${b[0] + dx}" y2="${b[1] + dy}"`;
        linea.innerHTML = `<line ${l}/><line class="brillo" ${l}/>`;
      }
    } else linea.innerHTML = '';
  }

  function pintarJugadores() {
    document.querySelectorAll('[data-marca-de]').forEach((el) => {
      const m = el.dataset.marcaDe === 'yo' ? E.mia : (E.mia === 'x' ? 'o' : 'x');
      el.innerHTML = `<img src="${IMG[m]}" alt="" class="h-3.5 w-3.5"> Con ${m.toUpperCase()}`;
    });
    $('jg-otro-linea').classList.toggle('hidden', !E.otro.en_linea);
    const juega = E.estado === 'jugando';
    $('jg-yo').classList.toggle('apagado', juega && !E.te_toca);
    $('jg-otro').classList.toggle('apagado', juega && E.te_toca);
    const emp = E.marcador.empates;
    $('jg-m-empates').textContent = emp ? `${emp} empate${emp === 1 ? '' : 's'}` : '';
    for (const [id, v] of [['jg-m-yo', E.marcador.yo], ['jg-m-otro', E.marcador.otro]]) {
      const el = $(id);
      if (el.textContent !== String(v)) { el.textContent = v; el.classList.remove('jg-salta'); void el.offsetWidth; el.classList.add('jg-salta'); }
    }
  }

  // Lo que viene de otra persona (nombre, foto) se limpia antes de meterlo en la página.
  const esc = (t) => String(t ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  function pintarAviso() {
    const caja = $('jg-aviso');
    const nombre = esc(E.otro.nombre);
    const av = (p) => `<span class="uv-avatar h-16 w-16 text-2xl">${p.avatar ? `<img src="${esc(p.avatar)}" alt="">` : esc(p.nombre[0].toUpperCase())}</span>`;
    if (E.estado === 'reto' && E.soy_retador) {
      caja.innerHTML = `<div class="uv-card jg-entra mt-4 p-6 text-center">
        <div class="flex items-center justify-center gap-3">${av(E.yo)}<span class="uv-titulo text-xl">vs</span>${av(E.otro)}</div>
        <p class="uv-titulo mt-4 text-2xl">Esperando a ${nombre}...</p>
        <p class="mt-1 font-semibold text-tinta-suave">Le enviamos tu reto. Cuando acepte, la partida empieza aquí mismo.</p>
        <div class="jg-puntos mt-5" aria-hidden="true"><i></i><i></i><i></i></div>
        <button type="button" class="uv-btn mt-5" data-accion="rechazar">Cancelar reto</button></div>`;
    } else if (E.estado === 'reto') {
      caja.innerHTML = `<div class="uv-card jg-entra mt-4 bg-sol-claro p-6 text-center">
        <div class="flex items-center justify-center gap-3">${av(E.otro)}<span class="uv-titulo text-xl">vs</span>${av(E.yo)}</div>
        <p class="uv-titulo mt-4 text-2xl">${nombre} te retó a <span class="whitespace-nowrap">0 mata 0</span></p>
        <div class="mt-5 grid grid-cols-2 gap-2.5"><button type="button" class="uv-btn justify-center" data-accion="rechazar">Ahora no</button>
        <button type="button" class="uv-btn uv-btn-tinta justify-center" data-accion="aceptar">¡Aceptar!</button></div></div>`;
    } else if (['rechazada', 'cancelada', 'vencida'].includes(E.estado)) {
      const txt = E.estado === 'vencida' ? 'El reto venció: nadie lo aceptó a tiempo.'
        : E.estado === 'cancelada' ? (E.soy_retador ? 'Cancelaste el reto.' : `${nombre} canceló el reto.`)
        : (E.soy_retador ? `${nombre} no puede jugar ahora.` : 'Rechazaste el reto.');
      caja.innerHTML = `<div class="uv-card jg-entra mt-4 p-6 text-center"><p class="uv-titulo text-2xl">${txt}</p>
        <div class="mt-5 grid grid-cols-2 gap-2.5"><a href="${raiz.dataset.juegosUrl}" class="uv-btn justify-center">Volver</a>
        <form method="post" action="${raiz.dataset.retarUrl}"><input type="hidden" name="csrfmiddlewaretoken" value="${window.csrfToken ? csrfToken() : ''}">
        <button class="uv-btn uv-btn-tinta w-full justify-center">Retar otra vez</button></form></div></div>`;
    } else caja.innerHTML = '';
  }

  function pintarResultado(anterior) {
    const caja = $('jg-resultado');
    $('jg-zona').hidden = E.estado !== 'jugando';
    $('jg-rendirse').classList.toggle('hidden', E.estado !== 'jugando');
    if (E.estado !== 'terminada') { caja.innerHTML = ''; return; }
    const recien = anterior && anterior.estado !== 'terminada';
    const nombre = esc(E.otro.nombre);
    let titulo, texto, fondo;
    if (E.gane === true) {
      titulo = '¡Ganaste!'; fondo = 'bg-menta-claro';
      texto = E.resultado === 'rendicion' ? `${nombre} se rindió.` : E.resultado === 'abandono' ? `${nombre} se fue de la partida.` : `Vas ${E.marcador.yo} – ${E.marcador.otro} contra ${nombre}.`;
    } else if (E.gane === false) {
      titulo = E.resultado === 'rendicion' ? 'Te rendiste' : `Ganó ${nombre}`; fondo = 'bg-coral-claro';
      texto = E.resultado === 'abandono' ? 'Se te acabó el tiempo varias veces seguidas.' : `Van ${E.marcador.yo} – ${E.marcador.otro}. ¡Pide la revancha!`;
    } else if (E.resultado === 'nadie') {
      titulo = 'Sin resultado'; fondo = 'bg-azul-claro'; texto = 'Ninguno de los dos jugó, así que esta no cuenta.';
    } else { titulo = 'Empate'; fondo = 'bg-azul-claro'; texto = `Nadie gana esta. Van ${E.marcador.yo} – ${E.marcador.otro}.`; }
    if (!E.cuenta && E.resultado === 'rendicion') texto = 'No cuenta en el marcador: todavía no habían jugado los dos.';
    let boton = `<button type="button" class="uv-btn uv-btn-tinta justify-center gap-1.5" data-accion="revancha">${ICONO_REPETIR} Revancha</button>`;
    let extra = '';
    const r = E.revancha;
    if (r && r.estado === 'jugando') { location.href = r.url; return; }
    if (r && r.estado === 'reto' && r.la_pedi) boton = `<span class="uv-btn justify-center opacity-70">Esperando a ${nombre}...</span>`;
    if (r && r.estado === 'reto' && !r.la_pedi) { extra = `<p class="mt-2 font-extrabold">¡${nombre} quiere la revancha!</p>`; boton = `<button type="button" class="uv-btn uv-btn-tinta justify-center gap-1.5 jg-late" data-accion="revancha">${ICONO_REPETIR} ¡Acepto!</button>`; }
    if (r && ['rechazada', 'vencida', 'cancelada'].includes(r.estado)) boton = `<span class="uv-btn justify-center opacity-70">Sin revancha</span>`;
    const racha = E.racha >= 2 ? `<span class="jg-racha">${ICONO_LLAMA} ¡${E.racha} seguidas!</span>` : '';
    const html = `<div class="uv-card jg-resultado ${recien ? 'jg-entra' : ''} ${fondo}"><p class="uv-titulo text-3xl leading-none">${titulo}</p>
      <p class="mt-1.5 font-semibold text-tinta-suave">${texto}</p>${extra}${racha}
      <div class="mt-3.5 grid grid-cols-2 gap-2.5"><a href="${raiz.dataset.juegosUrl}" class="uv-btn justify-center">Volver</a>${boton}</div></div>`;
    const firma = titulo + texto + extra + boton + racha;
    if (caja.dataset.firma !== firma) { caja.innerHTML = html; caja.dataset.firma = firma; }
    if (recien && E.cuenta) {
      if (E.gane === true) setTimeout(() => { SON.gana(); confeti(); vibrar([30, 40, 60]); }, 350);
      else if (E.gane === false) setTimeout(() => { SON.pierde(); vibrar(180); const t = $('jg-caja'); t.classList.add('jg-tiembla'); setTimeout(() => t.classList.remove('jg-tiembla'), 500); }, 300);
      else SON.empate();
    }
  }
  const ICONO_REPETIR = '<svg class="h-4 w-4" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M20 11a8.1 8.1 0 0 0 -15.5 -2m-.5 -4v4h4 M4 13a8.1 8.1 0 0 0 15.5 2m.5 4v-4h-4"/></svg>';
  const ICONO_LLAMA = '<svg class="h-4 w-4" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 12c2 -2.96 0 -7 -1 -8c0 3.038 -1.773 4.741 -3 6c-1.226 1.26 -2 3.24 -2 5a6 6 0 1 0 12 0c0 -1.532 -1.056 -3.94 -2 -5c-1.786 3 -2.791 3 -4 2z"/></svg>';

  function pintarTurno(anterior) {
    if (E.estado !== 'jugando') { cancelAnimationFrame(reloj); return; }
    $('jg-reloj').classList.toggle('suyo', !E.te_toca);
    $('jg-estado').innerHTML = E.te_toca ? '¡Te toca! <span class="jg-seg" id="jg-seg"></span>'
      : `<span class="jg-pensando">${esc(E.otro.nombre)} está pensando <i></i><i></i><i></i></span>`;
    if (E.te_toca && anterior && !anterior.te_toca && anterior.estado === 'jugando') { SON.turno(); vibrar(40); }
    limite = performance.now() + E.quedan_ms; ultimoTic = 0;
    cancelAnimationFrame(reloj); reloj = requestAnimationFrame(correReloj);
  }
  let pedidoPorTiempo = false;
  function correReloj(ahora) {
    if (E.estado !== 'jugando') return;
    const quedan = Math.max(0, limite - ahora), seg = Math.ceil(quedan / 1000);
    $('jg-barra').style.transform = `scaleX(${quedan / (E.seg_turno * 1000)})`;
    const el = $('jg-seg'); if (el) el.textContent = seg;
    const prisa = seg <= 5 && E.te_toca;
    $('jg-reloj').classList.toggle('prisa', prisa);
    if (prisa && seg !== ultimoTic && seg > 0) { ultimoTic = seg; SON.tic(); }
    if (quedan <= 0) {
      // Se acabó: el servidor juega por quien no jugó (le damos un instante por la red)
      if (!pedidoPorTiempo) { pedidoPorTiempo = true; setTimeout(() => { pedidoPorTiempo = false; consultar(); }, 500); }
      if (E.te_toca) avisar('¡Se acabó tu tiempo! Jugamos por ti');
      return;
    }
    reloj = requestAnimationFrame(correReloj);
  }

  function lanzarSticker(k, mio) {
    if (!stickerSrc[k]) return;
    SON.sticker(); vibrar(20);
    const ref = $(mio ? 'jg-yo' : 'jg-otro').getBoundingClientRect();
    const el = document.createElement('div'); el.className = 'jg-volando';
    el.innerHTML = `<img src="${stickerSrc[k]}" alt="" draggable="false">`;
    el.style.left = (mio ? Math.max(90, ref.left + 60) : Math.min(innerWidth - 90, ref.right - 60)) + 'px';
    el.style.top = (ref.bottom + 6) + 'px';
    document.body.appendChild(el); setTimeout(() => el.remove(), 2000);
  }

  function aplicar(nuevo) {
    if (nuevo.id !== ID) return;
    if (E && nuevo.version < E.version) return;  // llegó tarde una respuesta vieja
    const anterior = E;
    E = nuevo;
    pintarJugadores(); pintarAviso(); pintarTablero(anterior); pintarResultado(anterior); pintarTurno(anterior);
    if (E.stickers.otro.n > vistos.otro && E.stickers.otro.k) lanzarSticker(E.stickers.otro.k, false);
    vistos = { yo: Math.max(vistos.yo, E.stickers.yo.n), otro: E.stickers.otro.n };
  }

  // ───────── Lo que toca el jugador ─────────
  $('jg-tablero').addEventListener('click', (e) => {
    const c = e.target.closest('.jg-casilla');
    if (!c || !E.te_toca || enviando) return;
    const i = +c.dataset.i;
    if (E.tablero[i] !== '.') return;
    // Al instante en pantalla (el servidor confirma enseguida; si no valía, se corrige solo)
    const previo = E;
    E = { ...E, tablero: E.tablero.map((v, k) => (k === i ? E.mia : v)), te_toca: false };
    pintarTablero(previo); pintarTurno(null); pintarJugadores();
    enviando = true;
    enviar('jugar', { casilla: i }).finally(() => { enviando = false; });
  });
  $('jg-stickers').addEventListener('click', (e) => {
    const b = e.target.closest('button');
    if (!b) return;
    const cont = $('jg-stickers');
    if (cont.classList.contains('espera')) return;
    cont.classList.add('espera'); setTimeout(() => cont.classList.remove('espera'), 1300);
    lanzarSticker(b.dataset.k, true);
    vistos.yo++;
    enviar('sticker', { k: b.dataset.k });
  });
  $('jg-rendirse').addEventListener('click', () => {
    if (confirm('¿Seguro que te rindes? Cuenta como partida perdida.')) enviar('rendirse');
  });
  raiz.addEventListener('click', (e) => {
    const b = e.target.closest('[data-accion]');
    if (!b) return;
    b.disabled = true;
    enviar(b.dataset.accion).finally(() => { b.disabled = false; });
  });

  // ───────── Enterarse de los cambios ─────────
  document.addEventListener('univoz:juego', (e) => {
    const d = e.detail || {};
    if (d.id === ID && d.v > E.version) consultar();
    else if (E.revancha && d.id === E.revancha.id) consultar();
  });
  document.addEventListener('visibilitychange', () => { if (!document.hidden) consultar(); });
  window.addEventListener('pageshow', (e) => { if (e.persisted) consultar(); });  // Safari: volver con «atrás»
  // Sin websocket (redes que lo bloquean, o el servidor de desarrollo): se consulta cada 2,5 s mientras la
  // partida esté a la vista, también después de terminar (stickers y revancha siguen llegando). Con websocket,
  // solo de vez en cuando por si se perdió un aviso. Se deja de consultar tras 15 min sin cambios.
  let ultimoCambio = Date.now(), versionVista = E.version;
  setInterval(() => {
    if (document.hidden) return;
    if (E.version !== versionVista) { versionVista = E.version; ultimoCambio = Date.now(); }
    if (['rechazada', 'cancelada', 'vencida'].includes(E.estado) || Date.now() - ultimoCambio > 15 * 60 * 1000) return;
    const conSocket = window.UNIVOZ && UNIVOZ.modoPrivado && UNIVOZ.modoPrivado() === 'websocket';
    if (!conSocket || Date.now() % 10000 < 2600) consultar();
  }, 2500);

  aplicar(E);  // primera pintura (sin animaciones: el “anterior” es el mismo estado)
})();
