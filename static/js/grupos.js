/* grupos.js — grupos de chat (usuarios/grupos.py), en la página de Mensajes.
   “Grupo” (arriba de la lista de chats) abre #dialogo-grupo-nuevo: nombre, foto opcional y amigos
   (mínimo 2). Con un grupo abierto, su cabecera abre #dialogo-grupo-info: integrantes, añadir, quitar,
   hacer administrador, renombrar, foto, silenciar, salir y denunciar a alguien. */
(function () {
  'use strict';
  const AVISO = 'univoz:aviso-grupo';
  const nuevo = function () { return document.getElementById('dialogo-grupo-nuevo'); };
  const info = function () { return document.getElementById('dialogo-grupo-info'); };
  let fotoNueva = null;

  // Aviso que quedó pendiente de una acción que recargó la página (“Añadiste a Ana”)
  try {
    const pendiente = sessionStorage.getItem(AVISO);
    if (pendiente) { sessionStorage.removeItem(AVISO); window.addEventListener('load', function () { mostrarToast(pendiente, 'ok'); }); }
  } catch (_) {}

  async function postear(url, datos) {
    const res = await fetch(url, { method: 'POST', body: datos, headers: { 'X-CSRFToken': csrfToken(), 'X-Requested-With': 'XMLHttpRequest' } });
    const json = await res.json().catch(function () { return {}; });
    if (!res.ok) throw new Error(json.error || 'No se pudo completar. Intenta de nuevo.');
    return json;
  }

  function recargar(json) {
    try { if (json.mensaje) sessionStorage.setItem(AVISO, json.mensaje); } catch (_) {}
    if (json.destino) location.href = json.destino; else location.reload();
  }

  // ---------- Nuevo grupo ----------
  function estadoNuevo() {
    const d = nuevo();
    const elegidos = d.querySelectorAll('input[name=integrante]:checked').length;
    d.querySelector('[data-grupo-cuenta]').textContent = elegidos;
    d.querySelector('[data-grupo-crear]').disabled = elegidos < 2 || !d.querySelector('[data-grupo-nombre]').value.trim();
  }
  function errorNuevo(texto) {
    const p = nuevo().querySelector('[data-grupo-error]');
    p.textContent = texto || '';
    p.classList.toggle('hidden', !texto);
  }

  document.addEventListener('click', function (e) {
    if (!e.target.closest('[data-grupo-nuevo]')) return;
    const d = nuevo();
    if (!d) return;
    d.querySelector('form').reset();
    fotoNueva = null;
    const vista = d.querySelector('[data-grupo-foto-vista]');
    vista.classList.add('hidden');
    vista.removeAttribute('src');
    d.querySelectorAll('[data-grupo-persona]').forEach(function (f) { f.classList.remove('hidden'); });
    errorNuevo('');
    estadoNuevo();
    d.showModal();
    setTimeout(function () { d.querySelector('[data-grupo-nombre]').focus(); }, 50);
  });

  document.addEventListener('input', function (e) {
    if (e.target.matches('#dialogo-grupo-nuevo [data-grupo-buscar]')) {
      const q = e.target.value.trim().toLowerCase().replace(/^@/, '');
      nuevo().querySelectorAll('[data-grupo-persona]').forEach(function (f) { f.classList.toggle('hidden', !!q && !f.dataset.grupoPersona.includes(q)); });
    }
    if (e.target.matches('#dialogo-grupo-nuevo [data-grupo-nombre]')) estadoNuevo();
  });

  document.addEventListener('change', async function (e) {
    if (e.target.matches('#dialogo-grupo-nuevo input[name=integrante]')) estadoNuevo();
    if (e.target.matches('#dialogo-grupo-nuevo [data-grupo-foto]')) {
      const archivo = e.target.files && e.target.files[0];
      e.target.value = '';
      if (!archivo) return;
      fotoNueva = window.comprimirImagen ? await window.comprimirImagen(archivo, 800) : archivo;
      const vista = nuevo().querySelector('[data-grupo-foto-vista]');
      vista.src = URL.createObjectURL(fotoNueva);
      vista.classList.remove('hidden');
    }
    if (e.target.matches('#dialogo-grupo-info [data-grupo-cambiar-foto]')) {
      const archivo = e.target.files && e.target.files[0];
      e.target.value = '';
      if (!archivo) return;
      const datos = new FormData();
      datos.append('foto', window.comprimirImagen ? await window.comprimirImagen(archivo, 800) : archivo, 'grupo.jpg');
      try { recargar(await postear(urlAccion('foto'), datos)); } catch (err) { info().close(); mostrarToast(err.message, 'error'); }
    }
  });

  document.addEventListener('submit', async function (e) {
    const form = e.target;
    if (form.closest('#dialogo-grupo-nuevo')) {
      e.preventDefault();
      const boton = form.querySelector('[data-grupo-crear]');
      const datos = new FormData(form);
      datos.delete('foto');
      if (fotoNueva) datos.append('foto', fotoNueva, 'grupo.jpg');
      boton.disabled = true;
      boton.textContent = 'Creando...';
      errorNuevo('');
      try {
        const r = await postear(form.dataset.url, datos);
        location.href = r.url;
      } catch (err) {
        errorNuevo(err.message);
        boton.textContent = 'Crear grupo';
        estadoNuevo();
      }
      return;
    }
    const accion = form.dataset.grupoAccion;
    if (accion && form.closest('#dialogo-grupo-info')) {
      e.preventDefault();
      try { recargar(await postear(urlAccion(accion), new FormData(form))); }
      catch (err) { info().close(); mostrarToast(err.message, 'error'); }
    }
  });

  // ---------- Información del grupo ----------
  function urlAccion(accion) { return info().dataset.urlAcciones.replace('ACCION', accion); }

  document.addEventListener('click', async function (e) {
    if (e.target.closest('[data-grupo-info]') && info()) { info().showModal(); return; }

    const boton = e.target.closest('#dialogo-grupo-info [data-grupo-accion-boton]');
    if (boton) {
      if (boton.dataset.confirmar && !confirm(boton.dataset.confirmar)) return;
      const datos = new FormData();
      if (boton.dataset.usuario) datos.append('usuario', boton.dataset.usuario);
      boton.disabled = true;
      try { recargar(await postear(urlAccion(boton.dataset.grupoAccionBoton), datos)); }
      catch (err) { boton.disabled = false; info().close(); mostrarToast(err.message, 'error'); }
      return;
    }

    const denunciar = e.target.closest('#dialogo-grupo-info [data-grupo-denunciar]');
    if (denunciar && window.denunciarA) {
      info().close();
      window.denunciarA(denunciar.dataset.grupoDenunciar, denunciar.dataset.url);
    }
  });
})();
