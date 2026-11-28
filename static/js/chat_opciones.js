/* chat_opciones.js — Bloquear / Denunciar desde la lista de chats (usuarios/templates/usuarios/mensajes.html).
   Celular: mantener presionado un chat. PC: su botón “⋯” (o clic derecho). Abre #dialogo-chat-opciones;
   “Denunciar” abre #dialogo-denuncia: motivo, explicación larga y hasta 6 fotos de prueba que solo ve el
   equipo (usuarios/views.py denunciar_usuario). Los datos de cada chat van en data-* de su fila
   (usuarios/partials/lista_chats.html), que se vuelve a pintar en vivo: por eso todo va por delegación. */
(function () {
  'use strict';
  const MAX_FOTOS = 6;
  const PRESION_MS = 480;
  let fila = null, fotos = [], temporizador = null, inicio = null, huboPresionLarga = false;

  const $ = function (sel) { return document.querySelector(sel); };
  const opciones = function () { return document.getElementById('dialogo-chat-opciones'); };
  const denuncia = function () { return document.getElementById('dialogo-denuncia'); };
  const nombre = function () { return fila ? fila.dataset.chatUsuario : ''; };

  function abrir(f) {
    const d = opciones();
    if (!d || !f || d.open) return;
    fila = f;
    const avatar = d.querySelector('[data-opciones-avatar]');
    avatar.textContent = '';
    if (f.dataset.chatAvatar) {
      const img = document.createElement('img'); img.src = f.dataset.chatAvatar; img.alt = ''; avatar.appendChild(img);
    } else {
      avatar.textContent = nombre().charAt(0).toUpperCase();
    }
    d.querySelector('[data-opciones-nombre]').textContent = nombre();
    d.showModal();
  }

  async function postear(url, datos) {
    const res = await fetch(url, { method: 'POST', body: datos, headers: { 'X-CSRFToken': csrfToken(), 'X-Requested-With': 'XMLHttpRequest' } });
    const json = await res.json().catch(function () { return {}; });
    if (!res.ok) throw new Error(json.error || 'No se pudo completar. Intenta de nuevo.');
    return json;
  }

  // Tras bloquear: el chat desaparece de la lista y, si estabas dentro, se vuelve a la bandeja.
  function quitarChat(usuario) {
    document.querySelectorAll('.uv-chat-fila').forEach(function (f) { if (f.dataset.chatUsuario === usuario) f.remove(); });
    if (decodeURIComponent(location.pathname) === '/mensajes/' + usuario + '/') setTimeout(function () { location.href = '/mensajes/'; }, 900);
  }

  // ---------- Abrir: mantener presionado (táctil), clic derecho o “⋯” ----------
  document.addEventListener('pointerdown', function (e) {
    const f = e.pointerType === 'touch' && e.target.closest('#lista-amigos-sidebar .uv-chat-fila');
    if (!f) return;
    huboPresionLarga = false;
    inicio = { x: e.clientX, y: e.clientY };
    clearTimeout(temporizador);
    temporizador = setTimeout(function () {
      huboPresionLarga = true;
      try { if (navigator.vibrate) navigator.vibrate(20); } catch (_) {}
      abrir(f);
    }, PRESION_MS);
  });
  document.addEventListener('pointermove', function (e) {
    if (temporizador && inicio && Math.hypot(e.clientX - inicio.x, e.clientY - inicio.y) > 10) { clearTimeout(temporizador); temporizador = null; }
  });
  ['pointerup', 'pointercancel'].forEach(function (ev) {
    document.addEventListener(ev, function () { clearTimeout(temporizador); temporizador = null; });
  });
  // Tras mantener presionado, soltar no debe abrir el chat.
  document.addEventListener('click', function (e) {
    if (huboPresionLarga && e.target.closest('#lista-amigos-sidebar .uv-chat-fila')) {
      e.preventDefault(); e.stopPropagation(); huboPresionLarga = false;
    }
  }, true);
  document.addEventListener('contextmenu', function (e) {
    const f = e.target.closest('#lista-amigos-sidebar .uv-chat-fila');
    if (!f) return;
    e.preventDefault();
    clearTimeout(temporizador);
    abrir(f);
  });
  document.addEventListener('click', function (e) {
    const boton = e.target.closest('[data-chat-opciones]');
    if (boton) { e.preventDefault(); abrir(boton.closest('.uv-chat-fila')); }
  });

  // ---------- Bloquear ----------
  document.addEventListener('click', async function (e) {
    if (!e.target.closest('#dialogo-chat-opciones [data-opcion="bloquear"]') || !fila) return;
    const usuario = nombre(), url = fila.dataset.chatBloquear;
    opciones().close();
    if (!confirm('¿Bloquear a ' + usuario + '? No podrá escribirte ni ver lo que publicas, y tú tampoco verás lo suyo. Puedes desbloquearlo en Configuración.')) return;
    const datos = new FormData(); datos.append('accion', 'bloquear');
    try {
      const r = await postear(url, datos);
      mostrarToast(r.mensaje || ('Bloqueaste a ' + usuario + '.'), 'ok');
      quitarChat(usuario);
    } catch (error) { mostrarToast(error.message, 'error'); }
  });

  // ---------- Denunciar ----------
  function pintarFotos() {
    const d = denuncia();
    const caja = d.querySelector('[data-denuncia-fotos]'), agregar = d.querySelector('[data-denuncia-agregar]');
    caja.querySelectorAll('[data-foto]').forEach(function (n) { URL.revokeObjectURL(n.dataset.url); n.remove(); });
    fotos.forEach(function (archivo, i) {
      const url = URL.createObjectURL(archivo);
      const div = document.createElement('div');
      div.dataset.foto = i; div.dataset.url = url;
      div.className = 'relative aspect-square overflow-hidden rounded-xl border-2 border-tinta bg-papel';
      div.innerHTML = '<img alt="" class="h-full w-full object-cover">' +
        '<button type="button" data-quitar-foto="' + i + '" class="absolute right-1 top-1 grid h-6 w-6 cursor-pointer place-items-center rounded-full border-2 border-tinta bg-superficie text-xs font-extrabold" aria-label="Quitar foto">✕</button>';
      div.querySelector('img').src = url;
      caja.insertBefore(div, agregar);
    });
    agregar.classList.toggle('hidden', fotos.length >= MAX_FOTOS);
  }

  function error(texto) {
    const p = denuncia().querySelector('[data-denuncia-error]');
    p.textContent = texto || '';
    p.classList.toggle('hidden', !texto);
  }

  document.addEventListener('click', function (e) {
    if (!e.target.closest('#dialogo-chat-opciones [data-opcion="denunciar"]') || !fila) return;
    opciones().close();
    abrirDenuncia();
  });

  // Denunciar a alguien desde fuera de la lista de chats (p. ej. la información de un grupo, static/js/grupos.js)
  window.denunciarA = function (usuario, url) {
    const f = document.createElement('div');
    f.dataset.chatUsuario = usuario;
    f.dataset.chatDenunciar = url;
    fila = f;
    abrirDenuncia();
  };

  function abrirDenuncia() {
    const d = denuncia(), form = d.querySelector('form');
    form.reset();
    fotos = [];
    pintarFotos();
    error('');
    d.querySelector('[data-denuncia-cuenta]').textContent = '0';
    d.querySelector('[data-denuncia-titulo]').textContent = 'Denunciar a ' + nombre();
    d.querySelector('[data-denuncia-nombre]').textContent = nombre();
    d.showModal();
  }

  document.addEventListener('input', function (e) {
    if (e.target.matches('#dialogo-denuncia [data-denuncia-texto]')) {
      denuncia().querySelector('[data-denuncia-cuenta]').textContent = e.target.value.length;
    }
  });

  document.addEventListener('change', async function (e) {
    if (!e.target.matches('#dialogo-denuncia [data-denuncia-input]')) return;
    const elegidas = Array.from(e.target.files || []);
    e.target.value = '';
    const libres = MAX_FOTOS - fotos.length;
    if (elegidas.length > libres) error('Puedes adjuntar ' + MAX_FOTOS + ' fotos como máximo.'); else error('');
    for (const archivo of elegidas.slice(0, libres)) {
      fotos.push(window.comprimirImagen ? await window.comprimirImagen(archivo) : archivo);
    }
    pintarFotos();
  });

  document.addEventListener('click', function (e) {
    const quitar = e.target.closest('#dialogo-denuncia [data-quitar-foto]');
    if (!quitar) return;
    fotos.splice(Number(quitar.dataset.quitarFoto), 1);
    error('');
    pintarFotos();
  });

  document.addEventListener('submit', async function (e) {
    const form = e.target;
    if (!form.closest('#dialogo-denuncia') || !fila) return;
    e.preventDefault();
    const d = denuncia(), boton = d.querySelector('[data-denuncia-enviar]');
    const usuario = nombre(), url = fila.dataset.chatDenunciar;
    const datos = new FormData(form);
    fotos.forEach(function (archivo, i) { datos.append('prueba', archivo, archivo.name || ('prueba-' + (i + 1) + '.jpg')); });
    boton.disabled = true;
    boton.textContent = 'Enviando...';
    error('');
    try {
      const r = await postear(url, datos);
      d.close();
      mostrarToast(r.mensaje, 'ok');
      if (r.bloqueado) quitarChat(usuario);
    } catch (err) {
      error(err.message);  // dentro de la ventana: un aviso fuera quedaría detrás
    } finally {
      boton.disabled = false;
      boton.textContent = 'Enviar denuncia';
    }
  });
})();
