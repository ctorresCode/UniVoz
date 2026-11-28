/* fondo_chat.js — “Fondo del chat” (usuarios/fondos.py): el botón de la paleta en la cabecera del chat
   abre #dialogo-fondo. Vista previa al instante; al guardar se pinta en #chat-container sin recargar.
   Solo lo ve quien lo elige. */
(function () {
  'use strict';
  const dialogo = function () { return document.getElementById('dialogo-fondo'); };
  const $ = function (sel) { return dialogo().querySelector(sel); };
  let actual = {};
  try { actual = JSON.parse(document.getElementById('fondo-actual').textContent) || {}; } catch (_) {}
  let fotoNueva = null, urlFotoNueva = '';

  function clases(preset) { return preset ? 'uv-fondo-chat-' + preset + ' uv-chat-fondo-propio' : 'uv-fondo'; }

  // Cambia el fondo de un elemento (el chat o la vista previa) sin tocar el resto de sus clases
  function pintar(el, f) {
    (el.dataset.fondoClase || 'uv-fondo').split(' ').forEach(function (c) { if (c) el.classList.remove(c); });
    f.clase.split(' ').forEach(function (c) { el.classList.add(c); });
    el.dataset.fondoClase = f.clase;
    if (f.imagen) el.style.setProperty('--uv-fondo-img', 'url("' + f.imagen.replace(/"/g, '%22') + '")');
    else el.style.removeProperty('--uv-fondo-img');
    el.style.setProperty('--uv-velo', (f.velo == null ? 25 : f.velo) + '%');
  }

  function elegido() { const r = $('input[name=preset]:checked'); return r ? r.value : ''; }
  function fotoDisponible() { return urlFotoNueva || (actual.preset === 'foto' ? actual.imagen : ''); }

  function error(texto) {
    const p = $('[data-fondo-error]');
    p.textContent = texto || '';
    p.classList.toggle('hidden', !texto);
  }

  function previsualizar() {
    const preset = elegido();
    const velo = $('[data-fondo-velo]').value;
    pintar($('[data-fondo-vista]'), { clase: clases(preset), imagen: preset === 'foto' ? fotoDisponible() : '', velo: velo });
    $('[data-fondo-velo-valor]').textContent = velo + ' %';
    $('[data-fondo-foto-opciones]').classList.toggle('hidden', preset !== 'foto');
    const foto = fotoDisponible();
    const mini = $('[data-fondo-miniatura]');
    mini.style.backgroundImage = foto ? 'url("' + foto.replace(/"/g, '%22') + '")' : '';
    $('[data-fondo-miniatura-icono]').classList.toggle('hidden', !!foto);
    $('[data-fondo-elegir-texto]').textContent = foto ? 'Cambiar foto' : 'Elegir foto';
    error('');
  }

  function abrir() {
    const d = dialogo();
    if (!d) return;
    fotoNueva = null;
    if (urlFotoNueva) URL.revokeObjectURL(urlFotoNueva);
    urlFotoNueva = '';
    const radio = d.querySelector('input[name=preset][value="' + (actual.preset || '') + '"]') || d.querySelector('input[name=preset][value=""]');
    radio.checked = true;
    $('[data-fondo-velo]').value = actual.velo == null ? 25 : actual.velo;
    // Si el fondo de ahora es el general, se edita el general; si no, el de este chat
    const alcance = actual.preset && actual.alcance === 'todos' ? 'todos' : 'chat';
    d.querySelector('input[name=alcance][value="' + alcance + '"]').checked = true;
    const guardar = $('[data-fondo-guardar]');
    guardar.disabled = false;
    guardar.textContent = 'Guardar';
    previsualizar();
    d.showModal();
  }

  document.addEventListener('click', function (e) {
    if (e.target.closest('[data-fondo-abrir]')) abrir();
  });

  document.addEventListener('change', async function (e) {
    const d = dialogo();
    if (!d || !d.contains(e.target)) return;
    if (e.target.matches('input[name=preset]')) {
      previsualizar();
      // “Tu foto” sin foto todavía: directo a elegir una
      if (e.target.value === 'foto' && !fotoDisponible()) $('[data-fondo-archivo]').click();
    }
    if (e.target.matches('[data-fondo-archivo]')) {
      const archivo = e.target.files && e.target.files[0];
      e.target.value = '';
      if (!archivo) return;
      fotoNueva = window.comprimirImagen ? await window.comprimirImagen(archivo, 1600) : archivo;
      if (urlFotoNueva) URL.revokeObjectURL(urlFotoNueva);
      urlFotoNueva = URL.createObjectURL(fotoNueva);
      $('[data-fondo-opcion-foto]').checked = true;
      previsualizar();
    }
  });

  document.addEventListener('input', function (e) {
    if (e.target.matches('#dialogo-fondo [data-fondo-velo]')) previsualizar();
  });

  document.addEventListener('submit', async function (e) {
    const form = e.target;
    if (!form.closest('#dialogo-fondo')) return;
    e.preventDefault();
    const d = dialogo();
    const preset = elegido();
    if (preset === 'foto' && !fotoDisponible()) { error('Elige una foto para el fondo.'); return; }
    const datos = new FormData();
    datos.append('preset', preset);
    datos.append('velo', $('[data-fondo-velo]').value);
    datos.append('alcance', d.querySelector('input[name=alcance]:checked').value);
    if (d.dataset.grupo) datos.append('grupo', d.dataset.grupo);
    else if (d.dataset.chat) datos.append('chat', d.dataset.chat);
    if (preset === 'foto' && fotoNueva) datos.append('imagen', fotoNueva, 'fondo.jpg');
    const guardar = $('[data-fondo-guardar]');
    guardar.disabled = true;
    guardar.textContent = 'Guardando...';
    try {
      const res = await fetch(d.dataset.url, { method: 'POST', body: datos, headers: { 'X-CSRFToken': csrfToken(), 'X-Requested-With': 'XMLHttpRequest' } });
      const json = await res.json().catch(function () { return {}; });
      if (!res.ok) throw new Error(json.error || 'No se pudo guardar el fondo. Intenta de nuevo.');
      actual = json.fondo;
      const chat = document.getElementById('chat-container');
      if (chat) pintar(chat, actual);
      d.close();
      mostrarToast(json.mensaje || 'Fondo guardado.', 'ok');
    } catch (err) {
      error(err.message);
      guardar.disabled = false;
      guardar.textContent = 'Guardar';
    }
  });
})();
