/* comun.js — funciones comunes: CSRF de htmx, compresión de fotos, avisos (toast), compartir, menú ⋯, visor y cerrar sesión.
   Antes iba escrito dentro de cada página (usuarios/templates/base.html); en un archivo aparte el
   navegador lo guarda en caché una sola vez. Se carga en el mismo punto que el script original. */
function csrfToken() {
  const input = document.querySelector('input[name=csrfmiddlewaretoken]');
  return input ? input.value : '';
}

// Todas las peticiones htmx llevan el token CSRF (aunque el elemento no lo declare).
document.body.addEventListener('htmx:configRequest', function (e) {
  if (!e.detail.headers['X-CSRFToken']) e.detail.headers['X-CSRFToken'] = csrfToken();
});

// Reduce una foto en el navegador antes de subirla (máx. 1600 px, calidad 82 %).
// Una foto de móvil de ~5 MB queda en ~300 KB: la subida pasa de decenas de segundos a 1-2 s.
// Si algo falla (formato no soportado, navegador antiguo...), devuelve el archivo original.
window.comprimirImagen = async function (archivo, maxLado, calidad) {
  maxLado = maxLado || 1600;
  calidad = calidad || 0.82;
  if (!archivo || !archivo.type || !archivo.type.startsWith('image/') || archivo.type === 'image/gif') return archivo;
  try {
    let bitmap;
    try { bitmap = await createImageBitmap(archivo, { imageOrientation: 'from-image' }); }
    catch (e) { bitmap = await createImageBitmap(archivo); }

    const escala = Math.min(1, maxLado / Math.max(bitmap.width, bitmap.height));
    const ancho = Math.max(1, Math.round(bitmap.width * escala));
    const alto = Math.max(1, Math.round(bitmap.height * escala));
    const canvas = document.createElement('canvas');
    canvas.width = ancho;
    canvas.height = alto;
    const ctx = canvas.getContext('2d');

    // PNG/WebP pueden tener transparencia: se guardan como WebP. El resto como JPEG.
    const conTransparencia = archivo.type === 'image/png' || archivo.type === 'image/webp';
    const tipo = conTransparencia ? 'image/webp' : 'image/jpeg';
    if (!conTransparencia) {
      ctx.fillStyle = '#ffffff';
      ctx.fillRect(0, 0, ancho, alto);
    }
    ctx.drawImage(bitmap, 0, 0, ancho, alto);
    if (bitmap.close) bitmap.close();

    const blob = await new Promise(function (resolve) { canvas.toBlob(resolve, tipo, calidad); });
    if (!blob || blob.size >= archivo.size) return archivo;
    const extension = { 'image/webp': 'webp', 'image/png': 'png' }[blob.type] || 'jpg';
    const nombre = (archivo.name || 'imagen').replace(/\.[^.]+$/, '') + '.' + extension;
    return new File([blob], nombre, { type: blob.type, lastModified: Date.now() });
  } catch (e) {
    return archivo;
  }
};

window.comprimirImagenes = function (archivos) {
  return Promise.all(Array.from(archivos).map(function (a) { return window.comprimirImagen(a); }));
};

// Límite de subida por petición (fotos ya comprimidas en el navegador).
// Se deja margen para el resto de campos del formulario.
window.LIMITE_SUBIDA = 4 * 1024 * 1024;
window.MSG_SUBIDA_GRANDE = 'Las imágenes pesan demasiado (máximo 4 MB en total). Prueba con menos o con otras más ligeras.';
window.pesoArchivos = function (archivos) {
  return Array.from(archivos || []).reduce(function (total, a) { return total + (a ? a.size : 0); }, 0);
};

// Formularios normales con fotos: <input type="file" data-comprimir="1600"> reduce la foto
// al elegirla (lado mayor en px) y, al enviar, espera a que termine y comprueba el peso total.
(function () {
  const pendientes = new WeakMap();  // formulario -> Set de promesas en curso

  document.addEventListener('change', function (e) {
    const input = e.target;
    if (!input.matches || !input.matches('input[type=file][data-comprimir]') || !input.files.length) return;
    if (typeof DataTransfer === 'undefined') return;
    const form = input.form;
    const maxLado = parseInt(input.dataset.comprimir, 10) || 1600;
    const originales = Array.from(input.files);
    const tarea = Promise.all(originales.map(function (a) { return window.comprimirImagen(a, maxLado); }))
      .then(function (reducidos) {
        if (input.files.length !== originales.length || input.files[0] !== originales[0]) return;  // eligió otra
        const dt = new DataTransfer();
        reducidos.forEach(function (a) { dt.items.add(a); });
        input.files = dt.files;
      })
      .catch(function () {});
    if (!form) return;
    if (!pendientes.has(form)) pendientes.set(form, new Set());
    pendientes.get(form).add(tarea);
    tarea.then(function () { pendientes.get(form).delete(tarea); });
  }, true);

  document.addEventListener('submit', function (e) {
    const form = e.target;
    const inputs = form.querySelectorAll('input[type=file][data-comprimir]');
    if (!inputs.length) return;

    const enCurso = pendientes.get(form);
    if (enCurso && enCurso.size) {
      e.preventDefault();
      e.stopImmediatePropagation();
      const boton = e.submitter;
      const texto = boton && boton.textContent;
      if (boton) { boton.disabled = true; boton.textContent = 'Optimizando fotos...'; }
      Promise.all(Array.from(enCurso)).then(function () {
        if (boton) { boton.disabled = false; boton.textContent = texto; }
        if (form.requestSubmit) form.requestSubmit(boton || undefined); else form.submit();
      });
      return;
    }

    const peso = Array.from(inputs).reduce(function (t, i) { return t + window.pesoArchivos(i.files); }, 0);
    if (peso > window.LIMITE_SUBIDA) {
      e.preventDefault();
      e.stopImmediatePropagation();
      mostrarToast(window.MSG_SUBIDA_GRANDE, 'error');
    }
  }, true);
})();

function mostrarToast(texto, tipo) {
  const contenedor = document.getElementById('toasts');
  if (!contenedor || !texto) return;
  const toast = document.createElement('div');
  toast.textContent = texto;
  toast.setAttribute('role', tipo === 'error' ? 'alert' : 'status');
  toast.style.cssText = 'pointer-events:none; padding:10px 16px; border-radius:14px; font-size:14px; font-weight:800; border:2px solid #0f1b3d; box-shadow:3px 3px 0 #0f1b3d; transition:opacity .2s; color:' + (tipo === 'error' ? '#fff' : '#0f1b3d') + '; background:' + (tipo === 'error' ? '#ff5a4e' : '#ffd23f');
  contenedor.appendChild(toast);
  setTimeout(function () { toast.style.opacity = '0'; setTimeout(function () { toast.remove(); }, 250); }, 4000);
}

// Copia el enlace de una publicación (botón "Compartir").
function copiarEnlace(ruta) {
  const url = new URL(ruta, window.location.origin).href;
  const listo = function () { mostrarToast('Enlace copiado. ¡Compártelo!', 'ok'); };
  if (navigator.share && window.matchMedia('(pointer: coarse)').matches) {
    navigator.share({ url: url, title: 'UniVoz' }).catch(function () {});
  } else if (navigator.clipboard) {
    navigator.clipboard.writeText(url).then(listo, function () { prompt('Copia el enlace:', url); });
  } else {
    prompt('Copia el enlace:', url);
  }
}

// Eventos que envía el servidor con la cabecera HX-Trigger (foro/limites.py, reportes...).
document.body.addEventListener('mostrarError', function (e) { mostrarToast(e.detail.value, 'error'); });
document.body.addEventListener('mostrarAviso', function (e) { mostrarToast(e.detail.value, 'ok'); });

// Menú "⋯" de las tarjetas de hilo (inicio, perfil...).
document.addEventListener('click', function (event) {
  const boton = event.target.closest('.btn-opciones');
  if (!boton) {
    document.querySelectorAll('.menu-opciones').forEach(function (m) { m.classList.add('hidden'); });
    return;
  }
  event.preventDefault();
  event.stopPropagation();
  const menu = boton.nextElementSibling;
  if (menu && menu.classList.contains('menu-opciones')) {
    document.querySelectorAll('.menu-opciones').forEach(function (m) { if (m !== menu) m.classList.add('hidden'); });
    menu.classList.toggle('hidden');
  }
});

// Logout por POST con el token CSRF fresco de la página (el sidebar está cacheado).
async function cerrarSesion() {
  // Este dispositivo deja de recibir los avisos de esta cuenta (si entra otra persona en el mismo celular,
  // no le llegan los mensajes de la anterior). Como mucho 1,5 s: cerrar sesión nunca se queda colgado.
  try {
    const desvincular = (async () => {
      const reg = navigator.serviceWorker && await navigator.serviceWorker.getRegistration();
      const sus = reg && reg.pushManager && await reg.pushManager.getSubscription();
      if (!sus) return;
      await fetch('/push/desuscribir/', { method: 'POST', body: JSON.stringify({ endpoint: sus.endpoint }),
        headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken() } });
    })();
    await Promise.race([desvincular, new Promise((r) => setTimeout(r, 1500))]);
  } catch (e) { /* se cierra la sesión igual */ }
  if (window.UNIVOZ_PUSH) window.UNIVOZ_PUSH.olvidar();
  const form = document.createElement('form');
  form.method = 'post';
  form.action = window.UNIVOZ ? UNIVOZ.logoutUrl : '/logout/';
  const input = document.createElement('input');
  input.type = 'hidden';
  input.name = 'csrfmiddlewaretoken';
  input.value = csrfToken();
  form.appendChild(input);
  document.body.appendChild(form);
  form.submit();
}

function abrirVisorGlobal(src) {
    document.getElementById('img-visor-global').src = src;
    document.getElementById('visor-global').style.display = 'flex';
    document.documentElement.style.overflow = 'hidden';
}

function cerrarVisorGlobal() {
    document.getElementById('visor-global').style.display = 'none';
    document.documentElement.style.overflow = '';
    document.getElementById('img-visor-global').src = '';
}

document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape' && document.getElementById('visor-global').style.display === 'flex') {
        cerrarVisorGlobal();
    }
});

function marcarAvisoVisto(boton) {
  const url = boton.getAttribute('data-url');
  const contenedor = boton.closest('div[id^="aviso-"]');

  fetch(url, {
    method: 'POST',
    headers: {
      'X-CSRFToken': csrfToken(),
      'X-Requested-With': 'XMLHttpRequest'
    }
  })
    .then(res => res.json())
    .then(data => {
      if (data.status === 'ok' && contenedor) {
        contenedor.style.transition = 'opacity .15s ease';
        contenedor.style.opacity = '0';
        setTimeout(() => contenedor.remove(), 150);
      }
    })
    .catch(err => console.error('Error al marcar aviso como visto:', err));
}

// Hilos, comentarios... que llegan "en vivo" se insertan con insertAdjacentHTML y htmx no los conoce:
// sin esto, sus botones (like, votar en una encuesta...) no hacían nada hasta recargar la página.
document.addEventListener('DOMContentLoaded', function () {
  if (!window.htmx) return;
  new MutationObserver(function (cambios) {
    cambios.forEach(function (cambio) {
      cambio.addedNodes.forEach(function (nodo) {
        if (nodo.nodeType === 1 && (nodo.matches('[hx-get],[hx-post]') || nodo.querySelector('[hx-get],[hx-post]'))) htmx.process(nodo);
      });
    });
  }).observe(document.body, { childList: true, subtree: true });
});

// “← Volver” (foro/partials/volver.html): si la página anterior es justo esa, se vuelve con “atrás” en vez de
// abrirla de nuevo. Así el navegador puede enseñarla tal cual la dejaste, al instante y sin recargar nada
// (bfcache): las fotos ya pintadas, el scroll donde estaba. Si se llegó por otro camino, el enlace normal.
document.addEventListener('click', function (e) {
  const a = e.target.closest && e.target.closest('a[data-volver]');
  if (!a || e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
  let antes;
  try { antes = new URL(document.referrer); } catch (_) { return; }
  const destino = new URL(a.href, location.href);
  if (antes.origin !== location.origin || antes.pathname !== destino.pathname || history.length < 2) return;
  e.preventDefault();
  history.back();
});
