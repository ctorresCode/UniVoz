/* enviar.js — botón “Enviar” (avión de papel) de los hilos: mandarlos por el chat de UniVoz.
   Cualquier <button data-enviar-hilo="/hilo/<id>/enviar/" data-enviar-enlace="/detalle/<id>/"> abre
   la ventana #dialogo-enviar (foro/partials/dialogo_enviar.html) con tus chats (/chat/para-enviar/).
   Eliges hasta 10 personas, escribes un mensaje si quieres y llega a cada uno como un mensaje con la
   tarjeta del hilo (usuarios/views.py enviar_hilo). También: copiar el enlace u otras apps. */
(function () {
  'use strict';
  const MAX = 10;
  let urlEnvio = '', enlace = '', listaCargada = 0;

  const dialogo = () => document.getElementById('dialogo-enviar');

  function actualizarBoton() {
    const d = dialogo();
    const marcados = d.querySelectorAll('input[name=destinatario]:checked').length;
    const boton = d.querySelector('[data-enviar-boton]');
    boton.disabled = marcados === 0;
    boton.textContent = marcados > 1 ? 'Enviar a ' + marcados : 'Enviar';
    // Con 10 elegidos, el resto se bloquea (el servidor tampoco acepta más)
    d.querySelectorAll('input[name=destinatario]:not(:checked)').forEach(function (c) { c.disabled = marcados >= MAX; });
  }

  async function cargarLista() {
    const d = dialogo();
    const contenedor = d.querySelector('[data-enviar-lista]');
    // Se reutiliza 2 minutos (tus chats no cambian a cada rato); luego se vuelve a pedir.
    if (listaCargada && Date.now() - listaCargada < 120000) return;
    try {
      const res = await fetch('/chat/para-enviar/', { headers: { 'X-Requested-With': 'XMLHttpRequest' } });
      if (!res.ok) throw new Error();
      contenedor.innerHTML = await res.text();
      listaCargada = Date.now();
    } catch (_) {
      contenedor.innerHTML = '<p class="py-8 text-center text-sm font-bold text-coral">No se pudieron cargar tus chats. Revisa tu conexión.</p>';
    }
  }

  function filtrar(texto) {
    const d = dialogo();
    const q = texto.trim().toLowerCase().replace(/^@/, '');
    let visibles = 0;
    d.querySelectorAll('[data-enviar-persona]').forEach(function (fila) {
      const si = !q || fila.dataset.enviarPersona.includes(q);
      fila.classList.toggle('hidden', !si);
      if (si) visibles++;
    });
    const nadie = d.querySelector('[data-enviar-nadie]');
    if (nadie) nadie.classList.toggle('hidden', visibles > 0 || !d.querySelector('[data-enviar-persona]'));
  }

  document.addEventListener('click', async function (e) {
    const boton = e.target.closest('[data-enviar-hilo]');
    if (!boton) return;
    e.preventDefault();
    e.stopPropagation();  // la tarjeta del hilo no se abre
    const d = dialogo();
    if (!d) return;
    urlEnvio = boton.dataset.enviarHilo;
    enlace = new URL(boton.dataset.enviarEnlace, location.origin).href;
    const form = d.querySelector('form');
    form.reset();
    d.querySelector('[data-enviar-otras]').hidden = !navigator.share;
    d.showModal();
    await cargarLista();
    d.querySelectorAll('input[name=destinatario]').forEach(function (c) { c.checked = false; c.disabled = false; });
    filtrar('');
    actualizarBoton();
  });

  document.addEventListener('input', function (e) {
    if (e.target.matches('#dialogo-enviar [data-enviar-buscar]')) filtrar(e.target.value);
  });
  document.addEventListener('change', function (e) {
    if (e.target.matches('#dialogo-enviar input[name=destinatario]')) actualizarBoton();
  });

  document.addEventListener('click', function (e) {
    if (e.target.closest('#dialogo-enviar [data-enviar-copiar]')) {
      const d = dialogo();
      const listo = function () { d.close(); mostrarToast('Enlace copiado. ¡Compártelo!', 'ok'); };
      if (navigator.clipboard) navigator.clipboard.writeText(enlace).then(listo, function () { d.close(); prompt('Copia el enlace:', enlace); });
      else { d.close(); prompt('Copia el enlace:', enlace); }
    } else if (e.target.closest('#dialogo-enviar [data-enviar-otras]')) {
      dialogo().close();
      navigator.share({ url: enlace, title: 'UniVoz' }).catch(function () {});
    }
  });

  document.addEventListener('submit', async function (e) {
    const form = e.target;
    if (!form.closest('#dialogo-enviar')) return;
    e.preventDefault();
    const d = dialogo();
    const boton = d.querySelector('[data-enviar-boton]');
    boton.disabled = true;
    try {
      const res = await fetch(urlEnvio, {
        method: 'POST', body: new FormData(form),
        headers: { 'X-CSRFToken': csrfToken(), 'X-Requested-With': 'XMLHttpRequest' },
      });
      const datos = await res.json().catch(function () { return {}; });
      if (!res.ok) throw new Error(datos.error || 'No se pudo enviar. Intenta de nuevo.');
      d.close();
      mostrarToast(datos.mensaje || 'Enviado.', 'ok');
      // El avioncito de ese hilo (tarjeta del tablón o página del hilo) suma a quien lo acaba de enviar
      if (datos.hilo) document.querySelectorAll('[data-envios="' + datos.hilo + '"]').forEach(function (n) { n.textContent = datos.envios; });
    } catch (error) {
      d.close();  // el aviso no se vería detrás de la ventana
      mostrarToast(error.message || 'Sin conexión. Intenta de nuevo.', 'error');
    } finally {
      actualizarBoton();
    }
  });
})();
