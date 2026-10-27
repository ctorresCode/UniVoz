// Moderación: reportar (ventana compartida #dialogo-reporte) y acciones con confirmación
// (borrar comentario, bloquear/desbloquear). Todo por delegación de eventos, así funciona también
// con tarjetas que llegan después por htmx o en tiempo real.
//
//   <button data-reportar="/url/reportar/" data-reportar-titulo="Reportar comentario"
//           data-ocultar="#respuesta-12" data-destino="/a/donde/ir/">
//   <button data-accion="/url/" data-valor="bloquear" data-confirmar="¿Seguro?"
//           data-ocultar="#respuesta-12" data-recargar>
(function () {
  const AVISO_PENDIENTE = 'univoz:aviso';

  function cerrarMenus(elemento) {
    const menu = elemento.closest('.menu-opciones');
    if (menu) menu.classList.add('hidden');
  }

  function ocultar(selector) {
    if (!selector) return;
    document.querySelectorAll(selector).forEach(function (el) {
      el.style.transition = 'opacity .2s, transform .2s';
      el.style.opacity = '0';
      el.style.transform = 'scale(.98)';
      setTimeout(function () { el.remove(); }, 200);
    });
  }

  // Si hay que cambiar de página, el aviso se muestra al llegar a la siguiente.
  function irA(destino, aviso) {
    try { if (aviso) sessionStorage.setItem(AVISO_PENDIENTE, aviso); } catch (e) {}
    if (destino) window.location.href = destino; else window.location.reload();
  }

  async function enviar(url, cuerpo) {
    const res = await fetch(url, {
      method: 'POST',
      body: cuerpo,
      headers: { 'X-Requested-With': 'XMLHttpRequest', 'X-CSRFToken': csrfToken() },
    });
    let datos = {};
    try { datos = await res.json(); } catch (e) {}
    if (!res.ok || !datos.ok) throw new Error(datos.error || 'No se pudo completar. Intenta de nuevo.');
    return datos;
  }

  function terminar(boton, datos) {
    if (boton.dataset.destino || boton.hasAttribute('data-recargar')) {
      irA(boton.dataset.destino || datos.destino, datos.mensaje);
      return;
    }
    ocultar(boton.dataset.ocultar);
    mostrarToast(datos.mensaje, 'ok');
  }

  // ---------- Ventana de reporte ----------
  let botonReporte = null;

  document.addEventListener('click', function (e) {
    const boton = e.target.closest('[data-reportar]');
    if (!boton) return;
    e.preventDefault();
    e.stopPropagation();
    cerrarMenus(boton);
    const dialogo = document.getElementById('dialogo-reporte');
    if (!dialogo) return;
    botonReporte = boton;
    const form = dialogo.querySelector('form');
    form.reset();
    form.action = boton.dataset.reportar;
    document.getElementById('dialogo-reporte-titulo').textContent = boton.dataset.reportarTitulo || 'Reportar';
    dialogo.showModal();
  });

  document.addEventListener('click', function (e) {
    const cerrar = e.target.closest('[data-cerrar-dialogo]');
    if (cerrar) cerrar.closest('dialog').close();
    // Clic en el fondo oscuro (fuera de la tarjeta) también cierra, salvo las que llevan data-fijo (bienvenida de las notificaciones)
    if (e.target.tagName === 'DIALOG' && e.target.classList.contains('uv-dialogo') && !e.target.hasAttribute('data-fijo')) e.target.close();
  });

  document.addEventListener('submit', async function (e) {
    const form = e.target;
    if (!form.closest('#dialogo-reporte')) return;
    e.preventDefault();
    const enviarBtn = form.querySelector('button[type=submit]');
    enviarBtn.disabled = true;
    try {
      const datos = await enviar(form.action, new FormData(form));
      form.closest('dialog').close();
      if (botonReporte) terminar(botonReporte, datos);
    } catch (error) {
      form.closest('dialog').close();  // el aviso no se vería detrás de la ventana
      mostrarToast(error.message, 'error');
    } finally {
      enviarBtn.disabled = false;
    }
  });

  // ---------- Acciones con confirmación ----------
  document.addEventListener('click', async function (e) {
    const boton = e.target.closest('[data-accion]');
    if (!boton) return;
    e.preventDefault();
    e.stopPropagation();
    cerrarMenus(boton);
    if (boton.dataset.confirmar && !window.confirm(boton.dataset.confirmar)) return;

    const cuerpo = new FormData();
    if (boton.dataset.valor) cuerpo.append('accion', boton.dataset.valor);
    boton.disabled = true;
    try {
      terminar(boton, await enviar(boton.dataset.accion, cuerpo));
    } catch (error) {
      mostrarToast(error.message, 'error');
    } finally {
      boton.disabled = false;
    }
  });

  // Aviso que dejó la página anterior
  let pendiente = null;
  try { pendiente = sessionStorage.getItem(AVISO_PENDIENTE); sessionStorage.removeItem(AVISO_PENDIENTE); } catch (e) {}
  if (pendiente) mostrarToast(pendiente, 'ok');
})();
