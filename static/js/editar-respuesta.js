/* editar-respuesta.js — “Editar” en el menú ⋯ de tus respuestas (foro/templates/foro/partials/menu_respuesta.html).
   La respuesta se convierte en una cajita en el mismo sitio: texto, y quitar o cambiar la foto (el sticker no se
   cambia). Solo los primeros 15 minutos; el servidor lo comprueba (foro.views.editar_respuesta). Al guardar,
   se recarga la página para ver la respuesta con la marca “editado”. */
(function () {
  if (window.__editarRespuesta) return;  // el script puede venir dos veces (caja del hilo y de la respuesta)
  window.__editarRespuesta = true;

  var CLASE_CAMPO = 'w-full resize-none rounded-xl border-2 border-tinta bg-superficie p-2.5 text-[15px] font-semibold leading-relaxed text-tinta outline-none focus:shadow-[3px_3px_0_var(--color-azul)]';

  function aviso(t, tipo) { if (window.mostrarToast) mostrarToast(t, tipo); }

  function abrir(boton) {
    var cuerpo = document.querySelector(boton.dataset.cuerpo);
    if (!cuerpo || cuerpo.querySelector('form[data-editando]')) return;
    var menu = boton.closest('.menu-opciones');
    if (menu) menu.classList.add('hidden');

    var original = Array.prototype.slice.call(cuerpo.children);
    original.forEach(function (el) { el.hidden = true; });

    var form = document.createElement('form');
    form.setAttribute('data-editando', '');
    form.className = 'mt-2 flex flex-col gap-2';
    form.innerHTML =
      '<label class="sr-only">Edita tu respuesta</label>' +
      '<textarea rows="3" maxlength="1000" class="' + CLASE_CAMPO + '"></textarea>' +
      '<div data-zona-foto class="flex flex-wrap items-center gap-2"></div>' +
      '<div class="flex items-center justify-end gap-2">' +
        '<button type="button" data-cancelar class="uv-btn uv-btn-sm">Cancelar</button>' +
        '<button type="submit" class="uv-btn uv-btn-azul uv-btn-sm">Guardar</button>' +
      '</div>';
    cuerpo.appendChild(form);

    var texto = form.querySelector('textarea');
    texto.value = boton.dataset.texto || '';
    var zona = form.querySelector('[data-zona-foto]');
    var quitarFoto = false, fotoNueva = null, urlNueva = null;

    function pintarFoto() {
      zona.innerHTML = '';
      if (boton.dataset.sticker) {
        var nota = document.createElement('p');
        nota.className = 'text-xs font-semibold text-tinta-suave';
        nota.textContent = 'El sticker no se puede cambiar. Si te equivocaste, borra la respuesta y manda otro.';
        zona.appendChild(nota);
        return;
      }
      var actual = urlNueva || (!quitarFoto && boton.dataset.foto);
      if (actual) {
        var img = document.createElement('img');
        img.src = actual; img.alt = 'Foto de la respuesta';
        img.className = 'h-20 rounded-xl border-2 border-tinta object-cover';
        zona.appendChild(img);
        var quitar = document.createElement('button');
        quitar.type = 'button'; quitar.className = 'uv-btn uv-btn-sm'; quitar.textContent = 'Quitar foto';
        quitar.onclick = function () {
          if (urlNueva) { URL.revokeObjectURL(urlNueva); urlNueva = null; fotoNueva = null; } else { quitarFoto = true; }
          pintarFoto();
        };
        zona.appendChild(quitar);
      }
      var etiqueta = document.createElement('label');
      etiqueta.className = 'uv-btn uv-btn-sm cursor-pointer';
      etiqueta.textContent = actual ? 'Cambiar foto' : 'Añadir foto';
      var input = document.createElement('input');
      input.type = 'file'; input.accept = 'image/jpeg,image/png,image/webp'; input.className = 'sr-only';
      input.onchange = async function () {
        var archivo = input.files[0];
        if (!archivo) return;
        fotoNueva = window.comprimirImagen ? await comprimirImagen(archivo, 1600) : archivo;
        if (urlNueva) URL.revokeObjectURL(urlNueva);
        urlNueva = URL.createObjectURL(fotoNueva);
        pintarFoto();
      };
      etiqueta.appendChild(input);
      zona.appendChild(etiqueta);
    }
    pintarFoto();
    texto.focus();
    texto.setSelectionRange(texto.value.length, texto.value.length);

    function cerrar() {
      if (urlNueva) URL.revokeObjectURL(urlNueva);
      form.remove();
      original.forEach(function (el) { el.hidden = false; });
    }
    form.querySelector('[data-cancelar]').onclick = cerrar;
    texto.addEventListener('keydown', function (e) {
      if (e.key === 'Escape') cerrar();
      else if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); form.requestSubmit(); }
    });

    form.addEventListener('submit', async function (e) {
      e.preventDefault();
      var guardar = form.querySelector('[type=submit]');
      guardar.disabled = true; guardar.textContent = fotoNueva ? 'Subiendo foto...' : 'Guardando...';
      var datos = new FormData();
      datos.append('contenido', texto.value);
      if (fotoNueva) datos.append('imagen', fotoNueva);
      else if (quitarFoto) datos.append('quitar_foto', '1');
      try {
        var r = await fetch(boton.dataset.editarRespuesta, {
          method: 'POST', body: datos, credentials: 'same-origin',
          headers: { 'X-CSRFToken': csrfToken(), 'X-Requested-With': 'XMLHttpRequest' },
        });
        var j = await r.json().catch(function () { return {}; });
        if (!r.ok) throw new Error(j.error || 'No se pudo guardar. Prueba de nuevo.');
        location.reload();
      } catch (error) {
        aviso(error.message, 'error');
        guardar.disabled = false; guardar.textContent = 'Guardar';
      }
    });
  }

  document.addEventListener('click', function (e) {
    var b = e.target.closest('[data-editar-respuesta]');
    if (!b) return;
    e.preventDefault();
    e.stopPropagation();  // que la tarjeta no abra la respuesta
    abrir(b);
  }, true);
})();
