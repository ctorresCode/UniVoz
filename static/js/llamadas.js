/* llamadas.js — llamadas de voz entre amigos (usuarios/llamadas.py). Se carga en todas las páginas con
   sesión, porque una llamada puede entrar en cualquier momento.

   El audio va de navegador a navegador con WebRTC (cifrado) y nunca pasa por el servidor. La
   negociación (oferta, respuesta y candidatos ICE) viaja por el websocket privado: estado.js reparte
   los mensajes {"t": "llamada", ...} como el evento 'univoz:llamada', y aquí se envían con
   UNIVOZ.enviarPrivado. La llamada que está sonando también llega por /estado/ (sin websocket o al
   abrir el push).

   Quien llama:  POST iniciar → «Llamando…» → evento «contestada» → oferta → respuesta → hablando.
   Quien recibe: evento «entrante» → Contestar (micrófono, POST contestar) → recibe la oferta → respuesta.
   Cualquiera:   Colgar (POST colgar) → evento «terminada» a los dos. */
(function () {
  'use strict';
  const raiz = document.getElementById('llamada');
  if (!raiz || !window.RTCPeerConnection) return;
  const $ = function (sel) { return raiz.querySelector(sel); };
  const url = function (clave, id) { return raiz.dataset[clave].replace('/0/', '/' + id + '/'); };

  let actual = null;           // la llamada en marcha: { id, rol, otro, ice, politica, stream, pc, ... }
  const vistas = new Set();    // llamadas entrantes ya mostradas (llegan por websocket y por /estado/)
  const TEXTO_FIN = {
    completada: 'Llamada terminada', rechazada: 'Llamada rechazada', perdida: 'No contestó',
    cancelada: 'Llamada cancelada', ocupado: 'Está en otra llamada',
  };

  // ------------------------------------------------------------------ red
  async function post(direccion, datos) {
    const cuerpo = new FormData();
    Object.keys(datos || {}).forEach(function (k) { cuerpo.append(k, datos[k]); });
    const res = await fetch(direccion, { method: 'POST', body: cuerpo, headers: { 'X-CSRFToken': csrfToken(), 'X-Requested-With': 'XMLHttpRequest' } });
    const json = await res.json().catch(function () { return {}; });
    if (!res.ok) throw new Error(json.error || 'No se pudo completar la llamada.');
    return json;
  }
  function senal(datos) {
    if (actual && window.UNIVOZ && UNIVOZ.enviarPrivado) UNIVOZ.enviarPrivado({ t: 'llamada', id: actual.id, senal: datos });
  }

  // ------------------------------------------------------------------ sonidos (sin archivos: Web Audio)
  let audioCtx = null, tono = null;
  function sonar(tipo) {
    callar();
    try {
      audioCtx = audioCtx || new (window.AudioContext || window.webkitAudioContext)();
      if (audioCtx.state === 'suspended') audioCtx.resume();
    } catch (_) { return; }
    // «tuu… tuu» para quien llama; timbre doble para quien recibe
    const patron = tipo === 'timbre' ? { f: [880, 660], on: 0.35, ciclo: 1.6, vol: 0.12 } : { f: [440, 480], on: 1.5, ciclo: 4, vol: 0.06 };
    const repetir = function () {
      if (!audioCtx) return;
      const t0 = audioCtx.currentTime;
      patron.f.forEach(function (f, i) {
        const osc = audioCtx.createOscillator(), gan = audioCtx.createGain();
        osc.frequency.value = f;
        gan.gain.setValueAtTime(0, t0 + (tipo === 'timbre' ? i * 0.4 : 0));
        gan.gain.linearRampToValueAtTime(patron.vol, t0 + (tipo === 'timbre' ? i * 0.4 : 0) + 0.02);
        gan.gain.setValueAtTime(patron.vol, t0 + (tipo === 'timbre' ? i * 0.4 : 0) + patron.on - 0.03);
        gan.gain.linearRampToValueAtTime(0, t0 + (tipo === 'timbre' ? i * 0.4 : 0) + patron.on);
        osc.connect(gan).connect(audioCtx.destination);
        osc.start(t0 + (tipo === 'timbre' ? i * 0.4 : 0));
        osc.stop(t0 + (tipo === 'timbre' ? i * 0.4 : 0) + patron.on + 0.05);
      });
      if (tipo === 'timbre' && navigator.vibrate) { try { navigator.vibrate([300, 200, 300]); } catch (_) {} }
    };
    repetir();
    tono = setInterval(repetir, patron.ciclo * 1000);
  }
  function callar() {
    clearInterval(tono); tono = null;
    if (navigator.vibrate) { try { navigator.vibrate(0); } catch (_) {} }
  }

  // ------------------------------------------------------------------ pantalla
  function mostrar(otro, estadoTexto, modo) {
    const av = $('[data-ll-avatar]');
    av.innerHTML = '';
    if (otro.avatar) { const img = document.createElement('img'); img.src = otro.avatar; img.alt = ''; av.appendChild(img); }
    else av.textContent = otro.inicial || (otro.usuario || '?').slice(0, 1).toUpperCase();
    $('[data-ll-nombre]').textContent = otro.usuario;
    estado(estadoTexto);
    modoBotones(modo);
    raiz.classList.remove('hidden');
    raiz.classList.add('flex');
    document.documentElement.classList.add('overflow-hidden');
  }
  function estado(texto) { $('[data-ll-estado]').textContent = texto; }
  function modoBotones(modo) {  // 'entrante' | 'llamando' | 'hablando' | 'fin'
    const ver = function (sel, si) { const b = $(sel); b.classList.toggle('hidden', !si); b.classList.toggle('flex', si); };
    ver('[data-ll-rechazar]', modo === 'entrante');
    ver('[data-ll-contestar]', modo === 'entrante');
    ver('[data-ll-silenciar]', modo === 'llamando' || modo === 'hablando');
    ver('[data-ll-colgar]', modo === 'llamando' || modo === 'hablando');
    $('[data-ll-onda]').classList.toggle('hidden', !(modo === 'entrante' || modo === 'llamando'));
    $('[data-ll-tiempo]').classList.toggle('hidden', modo !== 'hablando');
  }
  function ocultar() {
    raiz.classList.add('hidden');
    raiz.classList.remove('flex');
    document.documentElement.classList.remove('overflow-hidden');
  }

  // ------------------------------------------------------------------ micrófono y conexión
  async function microfono() {
    try {
      return await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true }, video: false });
    } catch (e) {
      throw new Error('Para llamar, permite que UniVoz use el micrófono.');
    }
  }

  function crearConexion() {
    const pc = new RTCPeerConnection({ iceServers: actual.ice, iceTransportPolicy: actual.politica });
    actual.stream.getTracks().forEach(function (t) { pc.addTrack(t, actual.stream); });
    pc.onicecandidate = function (e) { if (e.candidate) senal({ tipo: 'ice', candidato: e.candidate.toJSON() }); };
    pc.ontrack = function (e) {
      const audio = $('[data-ll-audio]');
      audio.srcObject = e.streams[0];
      const p = audio.play();
      if (p && p.catch) p.catch(function () {});
    };
    pc.onconnectionstatechange = function () {
      if (!actual || actual.pc !== pc) return;
      if (pc.connectionState === 'connected') hablando();
      else if (pc.connectionState === 'disconnected') estado('Reconectando…');
      else if (pc.connectionState === 'failed') { estado('Se perdió la conexión'); colgar(); }
    };
    actual.pc = pc;
    actual.candidatosPendientes = [];
    return pc;
  }

  async function manejarSenal(s) {
    const pc = actual.pc;
    if (s.tipo === 'oferta' && actual.rol === 'receptor') {
      await pc.setRemoteDescription(s.sdp);
      const respuesta = await pc.createAnswer();
      await pc.setLocalDescription(respuesta);
      senal({ tipo: 'respuesta', sdp: pc.localDescription.toJSON() });
      vaciarCandidatos();
    } else if (s.tipo === 'respuesta' && actual.rol === 'llamador') {
      await pc.setRemoteDescription(s.sdp);
      vaciarCandidatos();
    } else if (s.tipo === 'ice' && s.candidato) {
      if (pc.remoteDescription) await pc.addIceCandidate(s.candidato).catch(function () {});
      else actual.candidatosPendientes.push(s.candidato);
    }
  }
  function vaciarCandidatos() {
    const pendientes = actual.candidatosPendientes || [];
    actual.candidatosPendientes = [];
    pendientes.forEach(function (c) { actual.pc.addIceCandidate(c).catch(function () {}); });
  }

  function hablando() {
    if (!actual || actual.hablando) return;
    actual.hablando = true;
    callar();
    modoBotones('hablando');
    estado('En llamada');
    const inicio = Date.now(), reloj = $('[data-ll-tiempo]');
    const pintar = function () {
      const s = Math.floor((Date.now() - inicio) / 1000);
      reloj.textContent = Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0');
    };
    pintar();
    actual.reloj = setInterval(pintar, 1000);
    // «Sigo en la llamada»: si los dos navegadores dejan de decirlo, el servidor la da por terminada
    actual.latido = setInterval(function () {
      if (actual && window.UNIVOZ && UNIVOZ.enviarPrivado) UNIVOZ.enviarPrivado({ t: 'llamada', id: actual.id, latido: 1 });
    }, 10000);
  }

  function terminar(texto) {
    if (!actual) return;
    const llamada = actual;
    actual = null;
    callar();
    clearTimeout(llamada.sinRespuesta);
    clearInterval(llamada.reloj);
    clearInterval(llamada.latido);
    if (llamada.stream) llamada.stream.getTracks().forEach(function (t) { t.stop(); });
    if (llamada.pc) { try { llamada.pc.close(); } catch (_) {} }
    $('[data-ll-audio]').srcObject = null;
    modoBotones('fin');
    estado(texto || 'Llamada terminada');
    setTimeout(function () { if (!actual) ocultar(); }, 1600);
  }

  // ------------------------------------------------------------------ acciones
  async function llamar(boton) {
    if (actual) { mostrarToast('Ya estás en una llamada.', 'error'); return; }
    if (!(window.UNIVOZ && UNIVOZ.modoPrivado && UNIVOZ.modoPrivado() === 'websocket')) {
      mostrarToast('Sin conexión en tiempo real. Recarga la página e inténtalo de nuevo.', 'error');
      return;
    }
    const otro = { usuario: boton.dataset.llamar, avatar: boton.dataset.llamarAvatar || '', inicial: (boton.dataset.llamar || '?').slice(0, 1).toUpperCase() };
    actual = { id: null, rol: 'llamador', otro: otro };
    mostrar(otro, 'Preparando el micrófono…', 'llamando');
    try {
      actual.stream = await microfono();
      if (!actual) return;
      estado('Llamando…');
      sonar('espera');
      const r = await post(raiz.dataset.iniciar, { usuario: otro.usuario });
      if (!actual) return;  // colgó mientras tanto
      if (r.ocupado) { terminar(r.mensaje || TEXTO_FIN.ocupado); return; }
      Object.assign(actual, { id: r.id, ice: r.ice, politica: r.politica, otro: r.otro });
      if (actual.colgarAlTener) { colgar(); return; }
      // Avisos de esta llamada que llegaron antes que su id (p. ej. contestó rapidísimo)
      const tempranos = (actual.tempranos || []).filter(function (d) { return d.id === r.id; });
      actual.tempranos = [];
      for (const d of tempranos) await alEvento(d);
      if (!actual || actual.pc) return;
      // Si nadie contesta, «No contestó»
      actual.sinRespuesta = setTimeout(function () { colgar('sin_respuesta'); }, (r.timbre || 40) * 1000);
    } catch (e) {
      terminar(e.message);
      mostrarToast(e.message, 'error');
    }
  }

  async function contestar() {
    if (!actual || actual.rol !== 'receptor' || actual.contestando) return;
    actual.contestando = true;
    callar();
    estado('Conectando…');
    modoBotones('hablando');
    try {
      actual.stream = await microfono();
      const r = await post(url('contestar', actual.id));
      if (!actual) return;
      Object.assign(actual, { ice: r.ice, politica: r.politica });
      crearConexion();
      // Señales que llegaron mientras se pedía el micrófono
      const cola = actual.cola || [];
      actual.cola = [];
      for (const s of cola) await manejarSenal(s);
    } catch (e) {
      const id = actual && actual.id;
      terminar(e.message);
      if (id) post(url('colgar', id)).catch(function () {});
    }
  }

  async function rechazar() {
    if (!actual) return;
    const id = actual.id;
    terminar('Llamada rechazada');
    post(url('rechazar', id)).catch(function () {});
  }

  function colgar(motivo) {
    if (!actual) return;
    if (!actual.id) { actual.colgarAlTener = true; terminar(TEXTO_FIN.cancelada); return; }
    const id = actual.id;
    terminar(motivo === 'sin_respuesta' ? TEXTO_FIN.perdida : 'Llamada terminada');
    post(url('colgar', id), motivo ? { motivo: motivo } : {}).catch(function () {});
  }

  function silenciar() {
    if (!actual || !actual.stream) return;
    const pista = actual.stream.getAudioTracks()[0];
    if (!pista) return;
    pista.enabled = !pista.enabled;
    const mudo = !pista.enabled;
    $('[data-ll-silenciar]').setAttribute('aria-pressed', String(mudo));
    $('[data-ll-mic]').classList.toggle('hidden', mudo);
    $('[data-ll-mic-off]').classList.toggle('hidden', !mudo);
    $('[data-ll-silenciar-texto]').textContent = mudo ? 'Silenciado' : 'Silenciar';
    $('[data-ll-silenciar-boton]').classList.toggle('bg-white', mudo);
    $('[data-ll-silenciar-boton]').classList.toggle('bg-white/10', !mudo);  // si no, gana la transparente
    $('[data-ll-silenciar-boton]').classList.toggle('text-[#0f1b3d]', mudo);
  }

  // ------------------------------------------------------------------ eventos del servidor
  async function alEvento(d) {
    if (!d || !d.evento) return;
    if (d.evento === 'entrante') {
      if (actual || vistas.has(d.id)) return;
      vistas.add(d.id);
      actual = { id: d.id, rol: 'receptor', otro: d.de, cola: [] };
      mostrar(d.de, 'te está llamando…', 'entrante');
      sonar('timbre');
      // Si nadie toca nada, la pantalla se va sola cuando el que llama se rinda
      actual.sinRespuesta = setTimeout(function () { if (actual && actual.id === d.id && !actual.contestando) terminar('Llamada perdida'); }, ((d.timbre || 40) + 5) * 1000);
      return;
    }
    if (actual && actual.rol === 'llamador' && !actual.id) {  // aún no sabemos el id: se guarda para luego
      (actual.tempranos = actual.tempranos || []).push(d);
      return;
    }
    if (!actual || actual.id !== d.id) return;
    if (d.evento === 'contestada') {
      if (actual.rol === 'llamador' && !actual.pc) {
        clearTimeout(actual.sinRespuesta);
        callar();
        estado('Conectando…');
        modoBotones('hablando');
        const pc = crearConexion();
        const oferta = await pc.createOffer({ offerToReceiveAudio: true });
        await pc.setLocalDescription(oferta);
        senal({ tipo: 'oferta', sdp: pc.localDescription.toJSON() });
      } else if (actual.rol === 'receptor' && !actual.contestando) {
        terminar('Contestaste en otro dispositivo');  // la contestó otra pestaña
      }
    } else if (d.evento === 'senal') {
      if (!actual.pc) { (actual.cola = actual.cola || []).push(d.senal); return; }
      try { await manejarSenal(d.senal); } catch (e) { console.warn('Llamada: señal no válida', e); }
    } else if (d.evento === 'terminada') {
      terminar(TEXTO_FIN[d.estado] || 'Llamada terminada');
    }
  }
  document.addEventListener('univoz:llamada', function (e) { alEvento(e.detail); });
  // Por /estado/: la llamada que está sonando (sin websocket, o al abrir UniVoz desde el push)
  document.addEventListener('univoz:estado', function (e) { if (e.detail && e.detail.llamada) alEvento(e.detail.llamada); });

  // ------------------------------------------------------------------ botones
  document.addEventListener('click', function (e) {
    const b = e.target.closest('[data-llamar]');
    if (b) { e.preventDefault(); llamar(b); return; }
    if (e.target.closest('[data-llamar-de-nuevo]')) {
      const cabecera = document.querySelector('#chat-cabecera [data-llamar]');
      if (cabecera) llamar(cabecera);
      return;
    }
    if (!raiz.contains(e.target)) return;
    if (e.target.closest('[data-ll-contestar]')) contestar();
    else if (e.target.closest('[data-ll-rechazar]')) rechazar();
    else if (e.target.closest('[data-ll-colgar]')) colgar();
    else if (e.target.closest('[data-ll-silenciar]')) silenciar();
  });

  // Cerrar o recargar la página corta la llamada: se avisa antes y, si sale igual, se cuelga.
  window.addEventListener('beforeunload', function (e) {
    if (!actual || !actual.id || (actual.rol === 'receptor' && !actual.contestando)) return;
    e.preventDefault();
    e.returnValue = '';
  });
  // Una llamada que solo está sonando NO se rechaza al cambiar de página: la siguiente la vuelve a mostrar.
  window.addEventListener('pagehide', function () {
    if (!actual || !actual.id || (actual.rol === 'receptor' && !actual.contestando)) return;
    const datos = new FormData();
    datos.append('csrfmiddlewaretoken', csrfToken());
    if (navigator.sendBeacon) navigator.sendBeacon(url('colgar', actual.id), datos);
  });
})();
