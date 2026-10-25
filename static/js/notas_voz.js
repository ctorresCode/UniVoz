/* Notas de voz del chat (usuarios/audios.py las valida; partials/audio_mensaje.html las pinta).

   Grabar (como en WhatsApp): con la caja de texto vacía, el botón de enviar pasa a ser un micrófono.
   Mantener apretado graba, soltar envía, deslizar a la izquierda cancela. Menos de 1 s no se envía
   (toque sin querer: sale «Mantén apretado para grabar»); a los 3 min se envía sola.
   Formato: MP4/AAC si el navegador sabe (iPhone y Chrome actual: se oye en todos); si no, WebM/Opus.
   La onda (48 rayitas) se calcula aquí al grabar y viaja con el audio: la burbuja no descarga nada.

   Escuchar: play/pausa, tocar la onda salta a ese punto, 1x/1.5x/2x (cada nota la suya: subir una no
   cambia las demás) y, al acabar una nota, sigue sola la siguiente si el mensaje de justo debajo también
   es una nota de voz. */
(function () {
  'use strict';
  const form = document.getElementById('chat-form');
  const mic = document.getElementById('chat-mic');
  const enviarBtn = document.getElementById('chat-enviar');
  const input = document.getElementById('chat-input');
  const archivos = document.getElementById('chat-file');
  const barra = document.getElementById('chat-grabando');

  // =========================================================================== escuchar
  const VELOCIDADES = [1, 1.5, 2];
  const velocidadDe = function (nota) { return nota._velocidad || 1; };  // cada nota empieza en 1x
  let sonando = null;  // { nota, audio }

  const tiempo = function (s) { s = Math.max(0, Math.floor(s || 0)); return Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0'); };
  const duracionDe = function (nota, audio) {
    // Los audios grabados en el navegador vienen «a trozos» y dicen durar lo que el primer trozo (0,3 s)
    // hasta que se prepara (ver preparar): mientras tanto, la duración que se guardó al grabar
    return audio && audio._listo && isFinite(audio.duration) && audio.duration > 0 ? audio.duration : Number(nota.dataset.duracion) || 0;
  };

  // Para poder saltar a cualquier punto, el navegador tiene que conocer la duración real: se le pide ir
  // «al final» (currentTime enorme) y así la calcula; luego se vuelve a donde toque. Una vez por nota.
  function preparar(audio) {
    if (audio._preparando) return audio._preparando;
    audio._preparando = new Promise(function (listo) {
      let hecho = false;
      const fin = function () {
        if (hecho) return;
        hecho = true;
        audio._enPreparacion = false;
        audio._listo = true;
        listo();
      };
      // al final (así calcula la duración) y, cuando llegó de verdad, otra vez al principio
      const volver = function () {
        audio.addEventListener('seeked', fin, { once: true });
        try { audio.currentTime = 0; } catch (_) { fin(); }
      };
      const ir = function () {
        audio._enPreparacion = true;
        audio.addEventListener('seeked', volver, { once: true });
        try { audio.currentTime = 1e101; } catch (_) { fin(); }
      };
      setTimeout(fin, 3000);  // si el navegador no responde, no se espera más (suena igual, sin poder saltar)
      if (audio.readyState >= 1) ir(); else audio.addEventListener('loadedmetadata', ir, { once: true });
      audio.addEventListener('error', fin, { once: true });
    });
    return audio._preparando;
  }

  function pintar(nota, segundo, reproduciendo) {
    const audio = nota._audio;
    const total = duracionDe(nota, audio);
    const parte = total ? Math.min(1, segundo / total) : 0;
    const barras = nota.querySelectorAll('.uv-nv-barra');
    const hasta = Math.round(parte * barras.length);
    barras.forEach(function (b, i) { b.classList.toggle('oida', i < hasta); });
    nota.querySelector('[data-nv-tiempo]').textContent = reproduciendo || segundo > 0 ? tiempo(segundo) : tiempo(total);
    const onda = nota.querySelector('[data-nv-onda]');
    onda.setAttribute('aria-valuenow', String(Math.floor(segundo)));
    nota.querySelector('[data-nv-icono-play]').classList.toggle('hidden', !!reproduciendo);
    nota.querySelector('[data-nv-icono-pausa]').classList.toggle('hidden', !reproduciendo);
    nota.querySelector('[data-nv-play]').setAttribute('aria-label', (reproduciendo ? 'Pausar' : 'Reproducir') + ' nota de voz');
  }

  function audioDe(nota) {
    if (nota._audio) return nota._audio;
    const audio = new Audio(nota.dataset.src);
    audio.preload = 'auto';
    const preparada = function () { return audio._listo && !audio._enPreparacion; };  // mientras se prepara, sus saltos no cuentan
    audio.addEventListener('timeupdate', function () { if (preparada()) pintar(nota, audio.currentTime, !audio.paused); });
    audio.addEventListener('play', function () { if (preparada()) pintar(nota, audio.currentTime, true); });
    audio.addEventListener('pause', function () { if (preparada()) pintar(nota, audio.currentTime, false); });
    audio.addEventListener('ended', function () {
      if (!preparada()) return;  // el «ir al final» de preparar no cuenta como terminar
      audio.currentTime = 0;
      pintar(nota, 0, false);
      if (sonando && sonando.nota === nota) sonando = null;
      const siguiente = siguienteNota(nota);
      if (siguiente) reproducir(siguiente);
    });
    audio.addEventListener('error', function () {
      pintar(nota, 0, false);
      if (window.mostrarToast) mostrarToast('No se pudo reproducir la nota de voz. Recarga el chat e inténtalo otra vez.', 'error');
    });
    nota._audio = audio;
    return audio;
  }

  // La nota del mensaje de justo debajo (sin contar separadores de fecha ni nombres en los grupos)
  function siguienteNota(nota) {
    const mensaje = nota.closest('[id^="msg-"]');
    if (!mensaje) return null;
    let sig = mensaje.nextElementSibling;
    while (sig && !(sig.id && sig.id.indexOf('msg-') === 0)) sig = sig.nextElementSibling;
    return sig ? sig.querySelector('[data-nota-voz]') : null;
  }

  function reproducir(nota, desde) {
    if (sonando && sonando.nota !== nota) sonando.audio.pause();
    const audio = audioDe(nota);
    sonando = { nota: nota, audio: audio };
    const arrancar = function () {
      audio.muted = false;
      audio.playbackRate = velocidadDe(nota);
      if (typeof desde === 'number') { try { audio.currentTime = desde; } catch (_) {} }
      const p = audio.play();
      if (p && p.catch) p.catch(function () { pintar(nota, audio.currentTime, false); });
    };
    if (audio._listo) { arrancar(); return; }
    // Primera vez: se arranca ya, en silencio, dentro del toque (el iPhone solo deja sonar audio que empezó
    // con un toque); se para, se prepara para poder saltar y entonces suena desde donde toque.
    if (typeof desde !== 'number') desde = 0;
    pintar(nota, desde, true);
    audio.muted = true;
    const p0 = audio.play();
    Promise.resolve(p0).catch(function () {}).then(function () { audio.pause(); return preparar(audio); })
      .then(function () { if (sonando && sonando.nota === nota) arrancar(); else { audio.muted = false; pintar(nota, 0, false); } });
  }

  document.addEventListener('click', function (e) {
    const nota = e.target.closest('[data-nota-voz]');
    if (!nota) return;
    if (e.target.closest('[data-nv-play]')) {
      const audio = nota._audio;
      if (audio && !audio.paused) audio.pause(); else reproducir(nota);
    } else if (e.target.closest('[data-nv-onda]')) {
      const r = nota.querySelector('[data-nv-onda]').getBoundingClientRect();
      const parte = Math.min(1, Math.max(0, (e.clientX - r.left) / r.width));
      const audio = audioDe(nota);
      const seg = parte * duracionDe(nota, audio);
      if (audio.paused) reproducir(nota, seg); else { try { audio.currentTime = seg; } catch (_) {} }
      pintar(nota, seg, !audio.paused);
    } else if (e.target.closest('[data-nv-velocidad]')) {
      // Solo esta nota
      nota._velocidad = VELOCIDADES[(VELOCIDADES.indexOf(velocidadDe(nota)) + 1) % VELOCIDADES.length];
      nota.querySelector('[data-nv-velocidad]').textContent = nota._velocidad + 'x';
      if (nota._audio) nota._audio.playbackRate = nota._velocidad;
    }
  });
  // Con el teclado: flechas sobre la onda adelantan/atrasan 5 s
  document.addEventListener('keydown', function (e) {
    const onda = e.target.closest && e.target.closest('[data-nv-onda]');
    if (!onda || (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft')) return;
    e.preventDefault();
    const nota = onda.closest('[data-nota-voz]'), audio = audioDe(nota);
    const seg = Math.min(duracionDe(nota, audio), Math.max(0, audio.currentTime + (e.key === 'ArrowRight' ? 5 : -5)));
    try { audio.currentTime = seg; } catch (_) {}
    pintar(nota, seg, !audio.paused);
  });

  // Si la nota que suena desaparece del chat (quien la mandó la eliminó para todos, o se recargó la
  // conversación), se para: si no, seguiría sonando sin ningún botón para pararla.
  const contenedor = document.getElementById('chat-container');
  if (contenedor) new MutationObserver(function () {
    if (sonando && !document.contains(sonando.nota)) { sonando.audio.pause(); sonando = null; }
  }).observe(contenedor, { childList: true, subtree: true });

  if (!form || !mic || !enviarBtn || !input) return;

  // =========================================================================== micrófono o enviar
  const editando = document.getElementById('edit-preview');
  function actualizarBoton() {
    const vacio = !input.value.trim() && !(archivos && archivos.files && archivos.files.length)
      && (!editando || editando.classList.contains('hidden'));
    const grabando = form.classList.contains('uv-grabando');
    mic.classList.toggle('hidden', !vacio && !grabando);
    enviarBtn.classList.toggle('hidden', vacio || grabando);
  }
  input.addEventListener('input', actualizarBoton);
  if (archivos) archivos.addEventListener('change', actualizarBoton);
  form.addEventListener('reset', function () { setTimeout(actualizarBoton, 0); });
  if (editando) new MutationObserver(actualizarBoton).observe(editando, { attributes: true, attributeFilter: ['class'] });
  const vistaFotos = document.getElementById('chat-preview');
  if (vistaFotos) new MutationObserver(actualizarBoton).observe(vistaFotos, { attributes: true, attributeFilter: ['class'] });
  setInterval(actualizarBoton, 1000);  // por si el texto cambió por código (p. ej. al cancelar una edición)
  actualizarBoton();

  // =========================================================================== grabar
  const MAX = Number(form.dataset.maxSegundosVoz) || 180;
  const MIN = 1;
  const TIPOS = ['audio/mp4;codecs=mp4a.40.2', 'audio/mp4', 'audio/webm;codecs=opus', 'audio/webm'];
  const UMBRAL_CANCELAR = 90;  // px deslizando a la izquierda
  const tiempoGrabando = barra && barra.querySelector('[data-grabando-tiempo]');
  const avisoGrabando = barra && barra.querySelector('[data-grabando-aviso]');
  let g = null;  // la grabación en curso

  function tipoGrabacion() {
    if (!window.MediaRecorder || !MediaRecorder.isTypeSupported) return '';
    for (const t of TIPOS) if (MediaRecorder.isTypeSupported(t)) return t;
    return '';
  }

  function ayuda(motivo) {
    const d = document.getElementById('dialogo-microfono');
    const datos = window.UNIVOZ && UNIVOZ.ayudaMicrofono ? UNIVOZ.ayudaMicrofono(motivo) : null;
    if (!d || !datos) { if (window.mostrarToast) mostrarToast('Permite el micrófono en los ajustes del navegador para grabar notas de voz.', 'error'); return; }
    d.querySelector('[data-mic-titulo]').textContent = datos.titulo;
    const texto = d.querySelector('[data-mic-texto]');
    texto.textContent = (datos.texto || '').replace('no permite llamadas', 'no permite grabar notas de voz');
    texto.classList.toggle('hidden', !datos.texto);
    const pasos = d.querySelector('[data-mic-pasos]');
    pasos.innerHTML = '';
    datos.pasos.forEach(function (p) { const li = document.createElement('li'); li.textContent = p.replace('Al llamar, toca', 'Al grabar, toca').replace('vuelve a llamar', 'vuelve a intentarlo'); pasos.appendChild(li); });
    if (!d.open) d.showModal();
  }
  const dialogoMic = document.getElementById('dialogo-microfono');
  if (dialogoMic) dialogoMic.addEventListener('click', function (e) { if (e.target === dialogoMic || e.target.closest('[data-cerrar-dialogo]')) dialogoMic.close(); });

  async function permisoMicrofono() {
    try { return (await navigator.permissions.query({ name: 'microphone' })).state; } catch (_) { return 'desconocido'; }
  }

  function vibrar(ms) { if (navigator.vibrate) { try { navigator.vibrate(ms); } catch (_) {} } }

  function mostrarGrabando(si) {
    form.classList.toggle('uv-grabando', si);
    if (!si && barra) { barra.style.transform = ''; barra.style.opacity = ''; }
    if (tiempoGrabando) tiempoGrabando.textContent = '0:00';
    if (avisoGrabando) avisoGrabando.textContent = '‹ Desliza para cancelar';
    actualizarBoton();
  }

  function soltarMicro(grab) {
    clearInterval(grab.reloj);
    clearInterval(grab.muestreo);
    if (grab.stream) grab.stream.getTracks().forEach(function (t) { t.stop(); });
    if (grab.ctx) { try { grab.ctx.close(); } catch (_) {} }
  }

  async function empezar(e) {
    if (g) return;
    const tipo = tipoGrabacion();
    if (!tipo || !navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) { ayuda('navegador'); return; }
    g = { x0: e.clientX, puntero: e.pointerId, inicio: 0, soltado: false, cancelado: false, niveles: [] };
    const actual = g;
    // Primera vez: el navegador pregunta. Mientras sale el aviso no se puede «mantener», así que solo se pide permiso.
    if ((await permisoMicrofono()) === 'prompt') {
      try {
        const s = await navigator.mediaDevices.getUserMedia({ audio: true });
        s.getTracks().forEach(function (t) { t.stop(); });
        if (window.mostrarToast) mostrarToast('Listo. Ahora mantén apretado el micrófono para grabar.', 'ok');
      } catch (err) { ayuda(err && err.name === 'NotFoundError' ? 'sin_micro' : 'permiso'); }
      g = null;
      return;
    }
    try {
      actual.stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
    } catch (err) {
      g = null;
      const n = err && err.name;
      ayuda(n === 'NotFoundError' || n === 'OverconstrainedError' ? 'sin_micro' : (n === 'NotReadableError' || n === 'AbortError') ? 'ocupado' : 'permiso');
      return;
    }
    if (actual.soltado || actual.cancelado) {  // lo soltó antes de que el micrófono estuviera listo
      soltarMicro(actual); g = null;
      if (!actual.cancelado && window.mostrarToast) mostrarToast('Mantén apretado para grabar.', 'ok');
      return;
    }
    actual.tipo = tipo;
    actual.trozos = [];
    try {
      actual.grabadora = new MediaRecorder(actual.stream, { mimeType: tipo, audioBitsPerSecond: 32000 });
    } catch (_) {
      actual.grabadora = new MediaRecorder(actual.stream);
      actual.tipo = actual.grabadora.mimeType || tipo;
    }
    actual.grabadora.ondataavailable = function (ev) { if (ev.data && ev.data.size) actual.trozos.push(ev.data); };
    actual.grabadora.onstop = function () { terminado(actual); };
    // La onda: volumen cada 80 ms mientras se graba
    try {
      actual.ctx = new (window.AudioContext || window.webkitAudioContext)();
      const analizador = actual.ctx.createAnalyser();
      analizador.fftSize = 1024;
      actual.ctx.createMediaStreamSource(actual.stream).connect(analizador);
      const datos = new Uint8Array(analizador.fftSize);
      actual.muestreo = setInterval(function () {
        analizador.getByteTimeDomainData(datos);
        let suma = 0;
        for (let i = 0; i < datos.length; i++) { const v = (datos[i] - 128) / 128; suma += v * v; }
        actual.niveles.push(Math.sqrt(suma / datos.length));
      }, 80);
    } catch (_) { /* sin onda: el servidor pone una plana */ }
    actual.grabadora.start(250);
    actual.inicio = Date.now();
    vibrar(25);
    mostrarGrabando(true);
    actual.reloj = setInterval(function () {
      const s = (Date.now() - actual.inicio) / 1000;
      if (tiempoGrabando) tiempoGrabando.textContent = tiempo(s);
      if (s >= MAX) parar(true);  // 3 minutos: se envía sola
    }, 200);
  }

  function parar(enviar) {
    const actual = g;
    if (!actual) return;
    actual.soltado = true;
    if (!actual.grabadora) { if (!enviar) actual.cancelado = true; return; }  // aún pidiendo el micrófono
    actual.enviar = enviar;
    actual.segundos = (Date.now() - actual.inicio) / 1000;
    if (actual.grabadora.state !== 'inactive') actual.grabadora.stop();
    soltarMicro(actual);
    mostrarGrabando(false);
    g = null;
  }

  function onda(niveles) {
    // 48 rayitas del 1 al 9, normalizadas a lo más alto de la grabación
    const N = 48, salida = [];
    if (!niveles.length) return '';
    const max = Math.max.apply(null, niveles) || 1;
    for (let i = 0; i < N; i++) {
      const a = Math.floor(i * niveles.length / N), b = Math.max(a + 1, Math.floor((i + 1) * niveles.length / N));
      let m = 0;
      for (let j = a; j < b && j < niveles.length; j++) m = Math.max(m, niveles[j]);
      salida.push(1 + Math.round(8 * Math.min(1, m / max)));
    }
    return salida.join('');
  }

  async function terminado(grab) {
    if (!grab.enviar) return;
    if (grab.segundos < MIN) { if (window.mostrarToast) mostrarToast('Mantén apretado para grabar.', 'ok'); return; }
    const blob = new Blob(grab.trozos, { type: grab.tipo.split(';')[0] });
    const extension = blob.type.indexOf('mp4') >= 0 ? 'm4a' : 'webm';
    const datos = new FormData();
    datos.append('csrfmiddlewaretoken', form.querySelector('[name=csrfmiddlewaretoken]').value);
    datos.append('audio', blob, 'nota.' + extension);
    datos.append('audio_duracion', String(Math.min(grab.segundos, MAX)));
    datos.append('audio_onda', onda(grab.niveles));
    const respondido = document.getElementById('reply-id-input');
    if (respondido) datos.append('mensaje_respondido_id', respondido.value);
    mic.disabled = true;
    try {
      const r = await fetch(form.action, { method: 'POST', body: datos, headers: { 'X-Requested-With': 'XMLHttpRequest' } });
      if (!r.ok) {
        const j = await r.json().catch(function () { return {}; });
        throw new Error(j.error || 'No se pudo enviar la nota de voz. Intenta de nuevo.');
      }
      if (typeof window.cancelarRespuesta === 'function') window.cancelarRespuesta();
      if (window.traerNuevosChat) await window.traerNuevosChat({ bajar: true });
    } catch (err) {
      if (window.mostrarToast) mostrarToast(err.message || 'Sin conexión. Revisa tu internet e inténtalo de nuevo.', 'error');
    } finally {
      mic.disabled = false;
    }
  }

  mic.addEventListener('pointerdown', function (e) {
    if (e.pointerType === 'mouse' && e.button !== 0) return;
    e.preventDefault();
    try { mic.setPointerCapture(e.pointerId); } catch (_) {}
    empezar(e);
  });
  mic.addEventListener('pointermove', function (e) {
    if (!g || g.puntero !== e.pointerId || !g.inicio) return;
    const dx = Math.min(0, e.clientX - g.x0);
    if (barra) { barra.style.transform = 'translateX(' + Math.max(dx, -UMBRAL_CANCELAR) / 2 + 'px)'; barra.style.opacity = String(1 - Math.min(1, -dx / UMBRAL_CANCELAR) * 0.6); }
    if (dx <= -UMBRAL_CANCELAR) { vibrar([15, 40, 15]); parar(false); if (window.mostrarToast) mostrarToast('Nota de voz cancelada.', 'ok'); }
  });
  mic.addEventListener('pointerup', function (e) { if (g && g.puntero === e.pointerId) parar(true); });
  mic.addEventListener('pointercancel', function () { parar(false); });
  mic.addEventListener('contextmenu', function (e) { e.preventDefault(); });  // mantener apretado no abre el menú
  // Teclado: mantener Espacio o Intro sobre el micrófono graba; soltar envía; Esc cancela
  mic.addEventListener('keydown', function (e) {
    if ((e.key === ' ' || e.key === 'Enter') && !e.repeat) { e.preventDefault(); empezar({ clientX: 0, pointerId: 'teclado' }); }
  });
  mic.addEventListener('keyup', function (e) { if ((e.key === ' ' || e.key === 'Enter') && g) { e.preventDefault(); parar(true); } });
  document.addEventListener('keydown', function (e) { if (e.key === 'Escape' && g) parar(false); });
  // Si sale de la página o la oculta mientras graba, no se manda nada a medias
  document.addEventListener('visibilitychange', function () { if (document.hidden && g) parar(false); });
})();
