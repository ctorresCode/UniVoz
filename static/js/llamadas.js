/* llamadas.js — llamadas de voz entre amigos (usuarios/llamadas.py). Se carga en todas las páginas con
   sesión, porque una llamada puede entrar en cualquier momento.

   El audio va de navegador a navegador con WebRTC (cifrado) y nunca pasa por el servidor. La
   negociación (oferta, respuesta y candidatos ICE) viaja por el websocket privado: estado.js reparte
   los mensajes {"t": "llamada", ...} como el evento 'univoz:llamada', y aquí se envían con
   UNIVOZ.enviarPrivado. La llamada que está sonando también llega por /estado/ (sin websocket o al
   abrir el push).

   Quien llama:  POST iniciar → “Llamando...” → evento “contestada” → oferta → respuesta → hablando.
   Quien recibe: evento “entrante” → Contestar (micrófono, POST contestar) → recibe la oferta → respuesta.
   Cualquiera:   Colgar (POST colgar) → evento “terminada” a los dos.

   Modo marco: durante una llamada, ir a otra página de UniVoz la abre DENTRO de un marco a pantalla
   completa (#uv-marco) y esta página —la que lleva la llamada— sigue viva debajo. La barra de
   direcciones y el título siguen a la página de dentro y “atrás” funciona. La página de dentro sabe
   que está en el marco (window.parent.UNIVOZ_MARCO): no lleva llamadas propias, se las pide a esta. */
(function () {
  'use strict';
  const raiz = document.getElementById('llamada');

  // ---------- Página DENTRO del marco: la llamada la lleva la página de fuera
  let padre = null;
  try { if (window.parent !== window && window.parent.UNIVOZ_MARCO) padre = window.parent; } catch (_) {}
  if (padre) {
    if (raiz) raiz.remove();
    const avisar = function () { try { padre.UNIVOZ_MARCO.cargada(location.href, document.title); } catch (_) {} };
    avisar();
    window.addEventListener('pageshow', avisar);
    const titulo = document.querySelector('title');
    if (titulo) new MutationObserver(avisar).observe(titulo, { childList: true });
    document.addEventListener('click', function (e) {
      let b = e.target.closest('[data-llamar]');
      if (!b && e.target.closest('[data-llamar-de-nuevo]')) b = document.querySelector('#chat-cabecera [data-llamar]');
      if (!b) return;
      e.preventDefault();
      padre.UNIVOZ_MARCO.llamar(b.dataset.llamar, b.dataset.llamarAvatar || '');
    });
    return;
  }
  if (!raiz) return;
  const $ = function (sel) { return raiz.querySelector(sel); };
  const url = function (clave, id) { return raiz.dataset[clave].replace('/0/', '/' + id + '/'); };

  let actual = null;           // la llamada en marcha: { id, rol, otro, ice, politica, stream, pc, ... }
  const vistas = new Set();    // llamadas entrantes ya mostradas (llegan por websocket y por /estado/)
  let tituloOriginal = document.title;
  let parpadeo = null;
  // “Contestar” en la notificación abre /mensajes/<quien>/?llamada=<id>&contestar=1: se contesta sola
  const parametros = new URLSearchParams(location.search);
  let contestarAlLlegar = parametros.get('contestar') === '1' ? parseInt(parametros.get('llamada'), 10) : null;
  if (parametros.has('llamada')) {
    parametros.delete('llamada');
    parametros.delete('contestar');
    history.replaceState(null, '', location.pathname + (parametros.toString() ? '?' + parametros : '') + location.hash);
  }

  // El título de la pestaña parpadea mientras te llaman (por si el timbre no puede sonar)
  function parpadearTitulo(quien) {
    pararTitulo();
    let alterna = false;
    parpadeo = setInterval(function () {
      alterna = !alterna;
      document.title = alterna ? 'Llamada de ' + quien + '...' : tituloOriginal;
    }, 1000);
  }
  function pararTitulo() {
    clearInterval(parpadeo);
    parpadeo = null;
    document.title = tituloOriginal;
  }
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
    // “tuu... tuu” para quien llama; timbre doble para quien recibe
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
  // Los navegadores no dejan sonar nada en una página que no has tocado. El primer toque en UniVoz
  // (para bajar por los hilos, abrir un chat...) deja el audio listo: el timbre de la próxima llamada suena.
  function desbloquearAudio() {
    try {
      audioCtx = audioCtx || new (window.AudioContext || window.webkitAudioContext)();
      if (audioCtx.state === 'suspended') audioCtx.resume();
      // un instante de silencio: en iPhone es lo que de verdad lo desbloquea
      const b = audioCtx.createBuffer(1, 1, 22050), s = audioCtx.createBufferSource();
      s.buffer = b; s.connect(audioCtx.destination); s.start(0);
    } catch (_) {}
  }
  ['pointerdown', 'keydown', 'touchend'].forEach(function (tipo) {
    document.addEventListener(tipo, function una() {
      desbloquearAudio();
      document.removeEventListener(tipo, una, true);
    }, true);
  });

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
    ponerEnSuSitio();
  }
  function estado(texto) { $('[data-ll-estado]').textContent = texto; }
  function modoBotones(modo) {  // 'entrante' | 'llamando' | 'hablando' | 'ayuda' | 'fin'
    const ver = function (sel, si) { const b = $(sel); b.classList.toggle('hidden', !si); b.classList.toggle('grid', si); };
    ver('[data-ll-rechazar]', modo === 'entrante');
    ver('[data-ll-contestar]', modo === 'entrante');
    ver('[data-ll-silenciar]', modo === 'llamando' || modo === 'hablando');
    ver('[data-ll-colgar]', modo === 'llamando' || modo === 'hablando');
    ver('[data-ll-altavoz]', modo === 'hablando' && !!actual && !!actual.altavoz);
    $('[data-ll-reintentar]').classList.toggle('hidden', modo !== 'ayuda');
    $('[data-ll-cerrar]').classList.toggle('hidden', modo !== 'ayuda');
    $('[data-ll-ayuda]').classList.toggle('hidden', modo !== 'ayuda');
    $('[data-ll-onda]').classList.toggle('hidden', !(modo === 'entrante' || modo === 'llamando'));
    $('[data-ll-tiempo]').classList.toggle('hidden', modo !== 'hablando');
  }
  function ocultar() {
    tamano(false, true);
    raiz.classList.add('hidden');
    raiz.classList.remove('flex');
  }

  // ------------------------------------------------------------------ mover y agrandar la ventanita
  // Se arrastra desde cualquier parte que no sea un botón (dedo o ratón) y se queda donde se suelte;
  // el sitio se guarda como proporción de la pantalla, así sirve al girar el celular o en otra llamada.
  // Tocarla (o su botón) la abre en grande; se achica con su botón, tocando fuera o con Esc.
  const CLAVE_SITIO = 'uv-llamada-sitio';
  const MARGEN = 8;
  let arrastre = null;

  function colocar(x, y) {
    const r = raiz.getBoundingClientRect();
    const libreX = Math.max(0, innerWidth - r.width - MARGEN * 2), libreY = Math.max(0, innerHeight - r.height - MARGEN * 2);
    x = Math.min(Math.max(x, MARGEN), MARGEN + libreX);
    y = Math.min(Math.max(y, MARGEN), MARGEN + libreY);
    raiz.style.setProperty('--ll-x', x + 'px');
    raiz.style.setProperty('--ll-y', y + 'px');
    return { fx: libreX ? (x - MARGEN) / libreX : 0, fy: libreY ? (y - MARGEN) / libreY : 0 };
  }
  function sitioGuardado() {
    try { const s = JSON.parse(localStorage.getItem(CLAVE_SITIO) || 'null'); return s && typeof s.fx === 'number' ? s : null; } catch (_) { return null; }
  }
  function ponerEnSuSitio() {
    const s = sitioGuardado();
    if (!s || raiz.classList.contains('uv-ll-grande')) return;
    raiz.classList.add('uv-ll-movida');
    const r = raiz.getBoundingClientRect();
    colocar(MARGEN + s.fx * Math.max(0, innerWidth - r.width - MARGEN * 2), MARGEN + s.fy * Math.max(0, innerHeight - r.height - MARGEN * 2));
  }
  window.addEventListener('resize', function () { if (!raiz.classList.contains('hidden')) ponerEnSuSitio(); });

  raiz.addEventListener('pointerdown', function (e) {
    if (raiz.classList.contains('uv-ll-grande') || (e.pointerType === 'mouse' && e.button !== 0)) return;
    if (!e.target.closest('.uv-ll-agarre') || e.target.closest('button, a, input')) return;
    const r = raiz.getBoundingClientRect();
    arrastre = { id: e.pointerId, x0: e.clientX, y0: e.clientY, dx: e.clientX - r.left, dy: e.clientY - r.top, movida: false };
  });
  // movimiento y suelta en toda la ventana: un tirón rápido saca el puntero de la tarjeta antes de capturarlo
  window.addEventListener('pointermove', function (e) {
    if (!arrastre || e.pointerId !== arrastre.id) return;
    if (!arrastre.movida) {
      if (Math.hypot(e.clientX - arrastre.x0, e.clientY - arrastre.y0) < 6) return;  // todavía es un toque
      arrastre.movida = true;
      try { raiz.setPointerCapture(e.pointerId); } catch (_) {}
      raiz.classList.add('uv-ll-movida', 'uv-ll-arrastrando');
    }
    e.preventDefault();
    arrastre.sitio = colocar(e.clientX - arrastre.dx, e.clientY - arrastre.dy);
  });
  function soltar(e) {
    if (!arrastre || e.pointerId !== arrastre.id) return;
    const a = arrastre;
    arrastre = null;
    if (a.movida) {
      raiz.classList.remove('uv-ll-arrastrando');
      if (a.sitio) { try { localStorage.setItem(CLAVE_SITIO, JSON.stringify(a.sitio)); } catch (_) {} }
    } else if (e.type === 'pointerup') {
      tamano(true);  // un toque sin moverla: en grande (no se espera al “click”, que en algunos celulares no llega)
    }
  }
  window.addEventListener('pointerup', soltar);
  window.addEventListener('pointercancel', soltar);

  function tamano(grande, sinAnimar, enfocar) {
    if (raiz.classList.contains('uv-ll-grande') === grande) return;
    const tarjeta = raiz.querySelector('.uv-card');
    raiz.classList.toggle('uv-ll-grande', grande);
    raiz.setAttribute('aria-modal', String(grande));
    const b = $('[data-ll-tamano]');
    b.setAttribute('aria-label', grande ? 'Achicar' : 'Agrandar');
    b.title = grande ? 'Achicar' : 'Agrandar';
    $('[data-ll-agrandar]').classList.toggle('hidden', grande);
    $('[data-ll-achicar]').classList.toggle('hidden', !grande);
    if (!grande) ponerEnSuSitio();
    if (!sinAnimar) {
      tarjeta.classList.remove('uv-llamada-entra', 'uv-ll-cambia');
      void tarjeta.offsetWidth;
      tarjeta.classList.add('uv-ll-cambia');
      if (grande && enfocar) b.focus({ preventScroll: true });
    }
  }
  document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape' && raiz.classList.contains('uv-ll-grande')) tamano(false);
  });

  // ------------------------------------------------------------------ micrófono y conexión
  function plataforma() {
    const ua = navigator.userAgent || '';
    const app = ua.match(/Instagram|FBAN|FBAV|FB_IAB|TikTok|musical_ly|BytedanceWebview|Snapchat|Line\/|Twitter|LinkedInApp/i);
    const nombres = { instagram: 'Instagram', fban: 'Facebook', fbav: 'Facebook', fb_iab: 'Facebook', tiktok: 'TikTok', musical_ly: 'TikTok',
      bytedancewebview: 'TikTok', snapchat: 'Snapchat', 'line/': 'LINE', twitter: 'X (Twitter)', linkedinapp: 'LinkedIn' };
    return {
      enApp: app ? nombres[app[0].toLowerCase()] || 'otra app' : '',
      ios: /iPhone|iPad|iPod/i.test(ua) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1),
      android: /Android/i.test(ua),
      instalada: window.matchMedia('(display-mode: standalone)').matches || navigator.standalone === true,
    };
  }

  // Los pasos dependen del teléfono. Ojo: UniVoz es una web, el permiso es del NAVEGADOR (por eso
  // “UniVoz” no sale en los ajustes del teléfono, salvo la app instalada en Android).
  function ayudaMicrofono(motivo) {
    const p = plataforma();
    if (p.enApp || motivo === 'navegador') {
      return {
        titulo: 'Abre UniVoz en tu navegador',
        texto: p.enApp ? 'Estás dentro de ' + p.enApp + ', que no deja usar el micrófono.' : 'Este navegador no permite llamadas.',
        pasos: [p.ios ? 'Toca el botón de compartir o ⋯ y elige “Abrir en Safari”.' : 'Toca ⋮ (arriba a la derecha) y elige “Abrir en Chrome” o “Abrir en el navegador”.',
                'Entra con tu cuenta y vuelve a llamar.'],
      };
    }
    if (motivo === 'sin_micro') {
      return { titulo: 'No encontramos un micrófono', texto: '',
        pasos: ['Revisa que el micrófono no esté desactivado.', 'Si usas audífonos, conéctalos bien y vuelve a intentarlo.'] };
    }
    if (motivo === 'ocupado') {
      return { titulo: 'Otra app está usando el micrófono', texto: '',
        pasos: ['Cierra la otra llamada o la app que lo esté usando (WhatsApp, Meet, la grabadora...).', 'Vuelve a intentarlo.'] };
    }
    const texto = 'UniVoz es una página web: el permiso se le da al navegador, no a una app. Por eso “UniVoz” no aparece en los ajustes del teléfono.';
    if (p.ios && p.instalada) {
      return { titulo: 'Permite el micrófono', texto: texto, pasos: [
        'Abre Ajustes del iPhone → Apps → Safari → Micrófono y elige “Preguntar” o “Permitir” (en iOS 17 o antes: Ajustes → Safari).',
        'Cierra UniVoz del todo y vuelve a abrirlo.', 'Al llamar, toca “Permitir”.'] };
    }
    if (p.ios) {
      return { titulo: 'Permite el micrófono', texto: texto, pasos: [
        'En Safari, toca “aA” en la barra de la dirección.', 'Entra en “Configuración del sitio web” → “Micrófono” → “Permitir”.',
        'Si no ves esa opción: Ajustes del iPhone → Apps → Safari → Micrófono → “Preguntar” (en iOS 17 o antes: Ajustes → Safari).'] };
    }
    if (p.android && p.instalada) {
      return { titulo: 'Permite el micrófono', texto: 'Con la app instalada, el permiso es de la app de UniVoz o de Chrome.', pasos: [
        'Mantén presionado el ícono de UniVoz → “Información de la app” → “Permisos” → “Micrófono” → “Permitir”.',
        'Si no aparece ahí: Ajustes del teléfono → Aplicaciones → Chrome → Permisos → Micrófono → “Permitir mientras se usa la app”.'] };
    }
    if (p.android) {
      return { titulo: 'Permite el micrófono', texto: texto, pasos: [
        'Toca el ícono que está a la izquierda de la dirección (univoz.com.do).', 'Entra en “Permisos” → “Micrófono” → “Permitir”.',
        'Si sigue sin funcionar: Ajustes del teléfono → Aplicaciones → Chrome (o tu navegador) → Permisos → Micrófono → “Permitir mientras se usa la app”.'] };
    }
    return { titulo: 'Permite el micrófono', texto: '', pasos: [
      'Haz clic en el ícono que está a la izquierda de la dirección (univoz.com.do).', 'En “Micrófono”, elige “Permitir”.',
      'En Windows, revisa también Configuración → Privacidad y seguridad → Micrófono.'] };
  }

  function conAyuda(motivo) {
    const ayuda = ayudaMicrofono(motivo);
    const e = new Error(ayuda.titulo);
    e.ayuda = ayuda;
    return e;
  }

  async function microfono() {
    if (plataforma().enApp) throw conAyuda('navegador');
    if (!window.RTCPeerConnection || !navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) throw conAyuda('navegador');
    // iPhone (iOS 17+): decirle que es una llamada (graba y reproduce a la vez)
    try { if ('audioSession' in navigator) navigator.audioSession.type = 'play-and-record'; } catch (_) {}
    try {
      return await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true }, video: false });
    } catch (e) {
      const n = e && e.name;
      if (n === 'NotFoundError' || n === 'OverconstrainedError' || n === 'DevicesNotFoundError') throw conAyuda('sin_micro');
      if (n === 'NotReadableError' || n === 'AbortError' || n === 'TrackStartError') throw conAyuda('ocupado');
      throw conAyuda('permiso');
    }
  }

  // La ayuda dentro de la misma tarjeta, con “reintentar” y “cerrar” (o “rechazar” si te están llamando)
  let accionesAyuda = null;
  function mostrarAyuda(ayuda, acciones) {
    accionesAyuda = acciones;
    $('[data-ll-ayuda-titulo]').textContent = ayuda.titulo;
    $('[data-ll-ayuda-texto]').textContent = ayuda.texto || '';
    $('[data-ll-ayuda-texto]').classList.toggle('hidden', !ayuda.texto);
    const lista = $('[data-ll-ayuda-pasos]');
    lista.innerHTML = '';
    ayuda.pasos.forEach(function (paso) { const li = document.createElement('li'); li.textContent = paso; lista.appendChild(li); });
    $('[data-ll-cerrar]').textContent = acciones.cerrarTexto || 'Cerrar';
    estado('Falta el micrófono');
    modoBotones('ayuda');
  }

  function crearConexion() {
    const pc = new RTCPeerConnection({ iceServers: actual.ice, iceTransportPolicy: actual.politica });
    actual.stream.getTracks().forEach(function (t) { pc.addTrack(t, actual.stream); });
    pc.onicecandidate = function (e) { if (e.candidate) senal({ tipo: 'ice', candidato: e.candidate.toJSON() }); };
    pc.ontrack = function (e) {
      const audio = $('[data-ll-audio]');
      audio.srcObject = e.streams[0];
      const p = audio.play();
      if (p && p.catch) p.catch(function () {
        // El navegador no deja sonar sin tocar la página: el primer toque lo activa
        estado('Toca la pantalla para escuchar');
        raiz.addEventListener('click', function () { audio.play().catch(function () {}); if (actual && actual.hablando) estado('En llamada'); }, { once: true });
      });
    };
    pc.onconnectionstatechange = function () {
      if (!actual || actual.pc !== pc) return;
      if (pc.connectionState === 'connected') hablando();
      else if (pc.connectionState === 'disconnected') estado('Reconectando...');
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
    pararTitulo();
    prepararAltavoz();
    clearInterval(actual.repique);
    modoBotones('hablando');
    estado('En llamada');
    const inicio = Date.now(), reloj = $('[data-ll-tiempo]');
    actual.inicio = inicio;
    const pintar = function () {
      const s = Math.floor((Date.now() - inicio) / 1000);
      reloj.textContent = Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0');
      avisoEnCurso(reloj.textContent);
    };
    pintar();
    actual.reloj = setInterval(pintar, 1000);
    // “Sigo en la llamada”: si los dos navegadores dejan de decirlo, el servidor la da por terminada
    actual.latido = setInterval(function () {
      if (actual && window.UNIVOZ && UNIVOZ.enviarPrivado) UNIVOZ.enviarPrivado({ t: 'llamada', id: actual.id, latido: 1 });
    }, 10000);
  }

  // ------------------------------------------------------------------ aviso “En llamada” fuera de UniVoz
  // Con la llamada en marcha y UniVoz fuera de la vista (otra app, la pantalla de inicio), una notificación
  // fija dice con quién y cuánto tiempo va, con “Colgar”; tocarla vuelve a la llamada (sw.js). Se pone al
  // día cada segundo sin sonar ni vibrar, y se quita al volver a UniVoz (ahí ya se ve la ventanita).
  const ETIQUETA_EN_CURSO = 'llamada-en-curso';
  function avisoEnCurso(tiempo) {
    if (!actual || !actual.hablando || !navigator.serviceWorker || !('Notification' in window) || Notification.permission !== 'granted') return;
    if (!document.hidden) { if (actual.conAviso) quitarAvisoEnCurso(); return; }
    actual.conAviso = true;
    const quien = actual.otro.usuario, desde = actual.inicio;
    navigator.serviceWorker.ready.then(function (r) {
      if (!actual || !actual.hablando || !document.hidden) return;
      return r.showNotification('En llamada con ' + quien, {
        body: tiempo + '. Toca para volver a la llamada',
        tag: ETIQUETA_EN_CURSO, renotify: false, silent: true, requireInteraction: true, timestamp: desde,
        icon: '/static/img/icono-192.png', badge: '/static/img/badge-notificacion.png',
        actions: [{ action: 'colgar', title: 'Colgar' }],
        data: { enCurso: true, url: location.href },
      });
    }).catch(function () {});
  }
  function quitarAvisoEnCurso() {
    if (actual) actual.conAviso = false;
    if (!navigator.serviceWorker) return;
    navigator.serviceWorker.ready
      .then(function (r) { return r.getNotifications({ tag: ETIQUETA_EN_CURSO }); })
      .then(function (avisos) { avisos.forEach(function (a) { a.close(); }); })
      .catch(function () {});
  }
  document.addEventListener('visibilitychange', function () {
    if (actual && actual.hablando) avisoEnCurso($('[data-ll-tiempo]').textContent);
  });

  function terminar(texto) {
    if (!actual) return;
    const llamada = actual;
    actual = null;
    callar();
    pararTitulo();
    clearTimeout(llamada.sinRespuesta);
    clearInterval(llamada.repique);
    clearInterval(llamada.reloj);
    clearInterval(llamada.latido);
    quitarAvisoEnCurso();
    if (llamada.stream) llamada.stream.getTracks().forEach(function (t) { t.stop(); });
    if (llamada.pc) { try { llamada.pc.close(); } catch (_) {} }
    soltarAltavoz(llamada);
    $('[data-ll-audio]').srcObject = null;
    try { if ('audioSession' in navigator) navigator.audioSession.type = 'auto'; } catch (_) {}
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
    mostrar(otro, 'Preparando el micrófono...', 'llamando');
    try {
      actual.stream = await microfono();
      if (!actual) return;
      estado('Llamando...');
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
      // Si nadie contesta, “No contestó”
      actual.sinRespuesta = setTimeout(function () { colgar('sin_respuesta'); }, (r.timbre || 40) * 1000);
      // Mientras suena, su teléfono vuelve a sonar y vibrar cada pocos segundos (como una llamada, no como un mensaje)
      const id = r.id;
      actual.repique = setInterval(function () {
        if (!actual || actual.id !== id || actual.pc) return;
        post(url('repicar', id)).catch(function () {});
      }, 9000);
    } catch (e) {
      if (e.ayuda && actual && !actual.id) {
        callar();
        if (actual.stream) actual.stream.getTracks().forEach(function (t) { t.stop(); });
        actual = null;
        mostrarAyuda(e.ayuda, { reintentar: function () { llamar(boton); }, alCerrar: ocultar });
        return;
      }
      terminar(e.message);
      mostrarToast(e.message, 'error');
    }
  }

  async function contestar() {
    if (!actual || actual.rol !== 'receptor' || actual.contestando) return;
    actual.contestando = true;
    callar();
    pararTitulo();
    estado('Conectando...');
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
      if (e.ayuda && actual) {
        actual.contestando = false;
        callar();
        mostrarAyuda(e.ayuda, { reintentar: contestar, cerrarTexto: 'Rechazar', alCerrar: rechazar });
        return;
      }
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
    $('[data-ll-silenciar-boton]').classList.toggle('bg-tinta', mudo);
    $('[data-ll-silenciar-boton]').classList.toggle('text-superficie', mudo);
    $('[data-ll-silenciar-boton]').classList.toggle('bg-superficie', !mudo);  // si no, gana la de siempre
  }

  // ------------------------------------------------------------------ eventos del servidor
  async function alEvento(d) {
    if (!d || !d.evento) return;
    if (d.evento === 'entrante') {
      if (actual || vistas.has(d.id)) return;
      vistas.add(d.id);
      actual = { id: d.id, rol: 'receptor', otro: d.de, cola: [] };
      mostrar(d.de, 'te está llamando...', 'entrante');
      sonar('timbre');
      parpadearTitulo(d.de.usuario);
      if (contestarAlLlegar === d.id) {
        contestarAlLlegar = null;
        contestar();
        return;
      }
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
        estado('Conectando...');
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
    else if (e.target.closest('[data-ll-altavoz]')) cambiarAltavoz();
    else if (e.target.closest('[data-ll-reintentar]') && accionesAyuda) { const a = accionesAyuda; accionesAyuda = null; a.reintentar(); }
    else if (e.target.closest('[data-ll-cerrar]') && accionesAyuda) { const a = accionesAyuda; accionesAyuda = null; a.alCerrar(); }
    else if (e.target.closest('[data-ll-tamano]')) tamano(!raiz.classList.contains('uv-ll-grande'), false, e.detail === 0);  // e.detail 0: con el teclado
    else if (e.target === raiz) tamano(false);  // el fondo oscuro de alrededor (en grande)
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
  // ------------------------------------------------------------------ altavoz / auricular
  // Cada aparato lo permite a su manera:
  //  * computadora: se elige la salida de audio (setSinkId) entre las que tenga (altavoces, audífonos...);
  //  * Android (Chrome): no deja elegir la salida, pero el micrófono “Speakerphone” suena por el
  //    altavoz y “Headset earpiece” por el auricular: se cambia de micrófono sin cortar (replaceTrack);
  //  * iPhone (Safari): con el micrófono abierto suena por el auricular (pegado a la oreja); para el
  //    altavoz, el audio se reproduce por Web Audio, que iOS saca por el altavoz.
  // Si el aparato no permite ninguna de las tres, el botón no aparece.
  async function dispositivos(tipo) {
    try { return (await navigator.mediaDevices.enumerateDevices()).filter(function (d) { return d.kind === tipo; }); }
    catch (_) { return []; }
  }

  async function prepararAltavoz() {
    if (!actual || !navigator.mediaDevices || !navigator.mediaDevices.enumerateDevices) return;
    const p = plataforma();
    let modo = null;
    if (p.ios && (window.AudioContext || window.webkitAudioContext)) {
      modo = { tipo: 'ios', enAltavoz: false };  // con el micrófono abierto, iOS suena por el auricular
    } else if (p.android) {
      const entradas = await dispositivos('audioinput');
      const altavoz = entradas.find(function (d) { return /speaker/i.test(d.label); });
      const auricular = entradas.find(function (d) { return /earpiece/i.test(d.label); });
      if (altavoz && auricular && actual) {
        const pista = actual.stream && actual.stream.getAudioTracks()[0];
        modo = { tipo: 'android', altavoz: altavoz, auricular: auricular, enAltavoz: !/earpiece/i.test((pista && pista.label) || '') };
      }
    }
    if (!modo && typeof $('[data-ll-audio]').setSinkId === 'function') {
      const todas = await dispositivos('audiooutput');
      // “default” y “communications” son alias de otra salida: fuera si hay salidas de verdad
      const reales = todas.filter(function (d) { return d.deviceId !== 'default' && d.deviceId !== 'communications'; });
      const salidas = reales.length > 1 ? reales : todas;
      if (salidas.length > 1) modo = { tipo: 'salidas', salidas: salidas, indice: 0 };
    }
    if (!actual) return;
    actual.altavoz = modo;
    pintarAltavoz();
    if (actual.hablando) modoBotones('hablando');
  }

  function pintarAltavoz() {
    const b = $('[data-ll-altavoz]'), m = actual && actual.altavoz;
    const encendido = !!(m && m.tipo !== 'salidas' && m.enAltavoz);
    b.setAttribute('aria-pressed', String(encendido));
    b.classList.toggle('bg-tinta', encendido);
    b.classList.toggle('text-superficie', encendido);
    b.classList.toggle('bg-superficie', !encendido);
    b.title = !m || m.tipo === 'salidas' ? 'Cambiar por dónde se escucha' : (encendido ? 'Quitar el altavoz' : 'Poner el altavoz');
  }

  function nombreSalida(d) {
    const n = (d.label || '').replace(/\s*\(.*\)\s*$/, '');
    if (/speaker|altavoz|bocina|parlante/i.test(n)) return 'Altavoz';
    if (/earpiece|receiver|auricular del tel/i.test(n)) return 'Auricular';
    return n || 'Otra salida';
  }

  async function cambiarAltavoz() {
    const m = actual && actual.altavoz;
    if (!m) return;
    const audio = $('[data-ll-audio]');
    try {
      if (m.tipo === 'salidas') {
        m.indice = (m.indice + 1) % m.salidas.length;
        await audio.setSinkId(m.salidas[m.indice].deviceId);
        mostrarToast('Se escucha por: ' + nombreSalida(m.salidas[m.indice]), 'ok');
        return;
      }
      if (m.tipo === 'android') {
        // Otro micrófono = otra salida. La pista nueva entra en la llamada sin cortarla.
        const destino = m.enAltavoz ? m.auricular : m.altavoz;
        const vieja = actual.stream.getAudioTracks()[0];
        const nuevo = await navigator.mediaDevices.getUserMedia({ audio: { deviceId: { exact: destino.deviceId }, echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
        const pista = nuevo.getAudioTracks()[0];
        if (vieja) pista.enabled = vieja.enabled;  // si estaba silenciado, sigue silenciado
        const emisor = actual.pc && actual.pc.getSenders().find(function (s) { return s.track && s.track.kind === 'audio'; });
        if (emisor) await emisor.replaceTrack(pista);
        actual.stream.getTracks().forEach(function (t) { t.stop(); });
        actual.stream = nuevo;
        m.enAltavoz = !m.enAltavoz;
      } else if (m.tipo === 'ios') {
        audioCtx = audioCtx || new (window.AudioContext || window.webkitAudioContext)();
        if (audioCtx.state === 'suspended') await audioCtx.resume();
        if (!m.enAltavoz && audio.srcObject) {
          m.nodo = audioCtx.createMediaStreamSource(audio.srcObject);
          m.nodo.connect(audioCtx.destination);
          audio.muted = true;   // que no suene dos veces
        } else {
          if (m.nodo) { try { m.nodo.disconnect(); } catch (_) {} m.nodo = null; }
          audio.muted = false;
        }
        m.enAltavoz = !m.enAltavoz;
      }
      pintarAltavoz();
      mostrarToast(m.enAltavoz ? 'Altavoz activado' : 'Suena por el auricular: acerca el celular a la oreja', 'ok');
    } catch (_) {
      mostrarToast('No se pudo cambiar por dónde se escucha.', 'error');
    }
  }

  function soltarAltavoz(llamada) {
    const m = llamada && llamada.altavoz;
    if (m && m.nodo) { try { m.nodo.disconnect(); } catch (_) {} }
    $('[data-ll-audio]').muted = false;
  }

  // ------------------------------------------------------------------ modo marco: navegar sin cortar la llamada
  let marco = null, tituloAntesDelMarco = null;
  const enLlamada = function () { return !!(actual && actual.id); };
  window.UNIVOZ.enLlamada = enLlamada;  // estado.js: reconectar enseguida si el servidor se reinicia
  window.UNIVOZ.ayudaMicrofono = ayudaMicrofono;  // notas_voz.js: los mismos pasos según el teléfono

  // Volvió la conexión (p. ej. tras un reinicio del servidor): “sigo en la llamada” sin esperar al próximo latido
  document.addEventListener('univoz:conectado', function () {
    if (actual && actual.hablando && UNIVOZ.enviarPrivado) UNIVOZ.enviarPrivado({ t: 'llamada', id: actual.id, latido: 1 });
  });

  function abrirEnMarco(direccion, formulario) {
    if (!marco) {
      tituloAntesDelMarco = tituloOriginal;
      marco = document.createElement('iframe');
      marco.id = 'uv-marco';
      marco.name = 'uv-marco';
      marco.title = 'UniVoz';
      marco.setAttribute('allow', 'autoplay; clipboard-write; web-share; fullscreen');
      marco.addEventListener('load', alCargarMarco);
      document.body.appendChild(marco);
      document.documentElement.classList.add('uv-marco-activo');
      history.pushState({ uvMarco: true }, '', direccion || location.href);
    }
    if (formulario) {
      formulario.target = 'uv-marco';
      HTMLFormElement.prototype.submit.call(formulario);
      setTimeout(function () { formulario.removeAttribute('target'); }, 0);
    } else {
      marco.src = direccion;
    }
  }

  function alCargarMarco() {
    let doc = null;
    try { doc = marco.contentDocument; } catch (_) {}
    if (!doc || !doc.location || doc.location.href === 'about:blank') return;
    if (!doc.getElementById('llamada') && !doc.querySelector('script[src*="llamadas"]')) {
      // Cerró sesión (o una página sin sesión): fuera del marco, y si había llamada, se cuelga
      if (actual) colgar();
      location.href = doc.location.href;
    }
  }

  function cerrarMarco() {
    if (!marco) return;
    marco.remove();
    marco = null;
    document.documentElement.classList.remove('uv-marco-activo');
    tituloOriginal = tituloAntesDelMarco || tituloOriginal;
    if (!parpadeo) document.title = tituloOriginal;
  }

  // “Atrás” hasta antes del marco: se vuelve a ver esta página tal como estaba
  window.addEventListener('popstate', function (e) {
    if (marco && !(e.state && e.state.uvMarco)) cerrarMarco();
  });

  window.UNIVOZ_MARCO = {
    cargada: function (direccion, titulo) {
      if (!marco) return;
      try { history.replaceState({ uvMarco: true }, '', direccion); } catch (_) {}
      tituloOriginal = titulo || tituloOriginal;
      if (!parpadeo) document.title = tituloOriginal;
    },
    llamar: function (usuario, avatar) { llamar({ dataset: { llamar: usuario, llamarAvatar: avatar } }); },
  };

  // Durante una llamada, los enlaces y formularios de UniVoz van al marco. Se escucha en window (lo último
  // del recorrido del evento): si otro script ya se encargó (htmx, fetch...), no se toca.
  window.addEventListener('click', function (e) {
    if (!enLlamada() || e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    const a = e.target.closest && e.target.closest('a[href]');
    if (!a || raiz.contains(a) || (a.target && a.target !== '_self') || a.hasAttribute('download')) return;
    const destino = new URL(a.href, location.href);
    if (destino.origin !== location.origin || /^(mailto|tel|javascript):/i.test(a.getAttribute('href'))) return;
    if (destino.pathname === location.pathname && destino.search === location.search && destino.hash) return;  // ancla
    e.preventDefault();
    abrirEnMarco(destino.href);
  });
  window.addEventListener('submit', function (e) {
    if (!enLlamada() || e.defaultPrevented) return;
    const f = e.target;
    if (!(f instanceof HTMLFormElement) || (f.target && f.target !== '_self')) return;
    if (new URL(f.action || location.href, location.href).origin !== location.origin) return;
    e.preventDefault();
    abrirEnMarco(null, f);
  });

  // Tocar una notificación con una llamada en marcha no debe cortarla: el service worker pregunta
  // primero a la página (“abrir”), y ella decide (marco, o contestar si es la llamada que está sonando).
  if (navigator.serviceWorker) {
    navigator.serviceWorker.addEventListener('message', function (e) {
      if (!e.data) return;
      if (e.data.tipo === 'colgar') { if (actual && actual.id) colgar(); return; }  // “Colgar” del aviso “En llamada”
      if (e.data.tipo !== 'abrir') return;
      if (e.ports && e.ports[0]) e.ports[0].postMessage('ok');
      const u = new URL(e.data.url, location.href);
      const id = parseInt(u.searchParams.get('llamada'), 10);
      if (u.searchParams.get('contestar') === '1' && actual && actual.id === id && actual.rol === 'receptor') { contestar(); return; }
      if (enLlamada() || marco) abrirEnMarco(u.href);
      else location.href = u.href;
    });
  }
})();
