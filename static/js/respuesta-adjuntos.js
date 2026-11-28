/* respuesta-adjuntos.js — foto o sticker en la caja de respuesta de los hilos (foro/templates/foro/partials/form_respuesta.html).
   La foto se reduce en el navegador (data-comprimir, ver comun.js) y se envía con el formulario. Tocar un sticker
   lo envía al momento (con el texto escrito, si hay). “Crear” abre el editor en modo sticker (editor-fotos.js) y lo
   guarda en “Mis stickers”, los mismos del chat. El servidor revisa todo: foro/adjuntos_respuesta.py. */
(function () {
  document.querySelectorAll('form[data-adjuntos]').forEach(function (form) {
    var texto = form.querySelector('textarea[name=contenido]');
    var foto = form.querySelector('[data-adj-foto]');
    var vista = form.querySelector('[data-adj-vista]');
    var panel = form.querySelector('[data-adj-panel]');
    var botonStickers = form.querySelector('[data-adj-stickers]');
    var enviar = form.querySelector('[data-adj-enviar]');
    var gridMios = form.querySelector('[data-mis-stickers]');
    var stickerUnivoz = form.querySelector('input[name=sticker_univoz]');
    var stickerId = form.querySelector('input[name=sticker_id]');
    var urlVista = null;
    var enviando = false;

    function aviso(t, tipo) { if (window.mostrarToast) mostrarToast(t, tipo); }

    function quitarFoto() {
      foto.value = '';
      if (urlVista) URL.revokeObjectURL(urlVista);
      urlVista = null;
      vista.classList.add('hidden');
      texto.required = true;
    }

    foto.addEventListener('change', function () {
      if (!foto.files.length) return quitarFoto();
      if (urlVista) URL.revokeObjectURL(urlVista);
      urlVista = URL.createObjectURL(foto.files[0]);
      vista.querySelector('img').src = urlVista;
      vista.classList.remove('hidden');
      texto.required = false;  // con foto, el texto es opcional
      stickerUnivoz.value = ''; stickerId.value = '';
    });
    vista.querySelector('[data-adj-quitar]').addEventListener('click', quitarFoto);

    function elegirPestana(nombre) {
      panel.querySelectorAll('[data-pestana]').forEach(function (b) {
        var activa = b.dataset.pestana === nombre;
        b.classList.toggle('bg-tinta', activa);
        b.classList.toggle('text-papel', activa);
        b.setAttribute('aria-selected', activa);
      });
      panel.querySelectorAll('[data-grid]').forEach(function (g) { g.classList.toggle('hidden', g.dataset.grid !== nombre); });
      try { localStorage.setItem('univoz-pestana-stickers', nombre); } catch (e) { /* sin almacenamiento */ }
    }

    botonStickers.addEventListener('click', function () {
      var abrir = panel.classList.contains('hidden');
      panel.classList.toggle('hidden', !abrir);
      botonStickers.setAttribute('aria-expanded', abrir);
      botonStickers.classList.toggle('text-azul', abrir);
      if (abrir) {
        var pestana = 'univoz';
        try { pestana = localStorage.getItem('univoz-pestana-stickers') || 'univoz'; } catch (e) { /* sin almacenamiento */ }
        elegirPestana(pestana);
      }
    });

    function enviarSticker(campo, valor) {
      if (enviando) return;
      quitarFoto();  // un sticker va sin foto
      stickerUnivoz.value = campo === 'univoz' ? valor : '';
      stickerId.value = campo === 'id' ? valor : '';
      texto.required = false;
      form.requestSubmit();
    }

    panel.addEventListener('click', function (e) {
      var b = e.target.closest('button');
      if (!b) return;
      if (b.dataset.pestana) elegirPestana(b.dataset.pestana);
      else if (b.dataset.stickerUnivoz) enviarSticker('univoz', b.dataset.stickerUnivoz);
      else if (b.dataset.stickerId) enviarSticker('id', b.dataset.stickerId);
    });

    form.querySelector('[data-adj-crear]').addEventListener('change', async function () {
      var archivo = this.files[0];
      this.value = '';
      if (!archivo || !window.EditorFotos) return;
      var sticker = await window.EditorFotos.abrir(archivo, { modo: 'sticker' });
      if (!sticker) return;
      var datos = new FormData();
      datos.append('imagen', sticker);
      try {
        var r = await fetch(panel.dataset.urlCrear, {
          method: 'POST', body: datos, credentials: 'same-origin',
          headers: { 'X-CSRFToken': csrfToken(), 'X-Requested-With': 'XMLHttpRequest' },
        });
        var j = await r.json().catch(function () { return {}; });
        if (!r.ok) throw new Error(j.error || 'No se pudo crear el sticker.');
        var b = document.createElement('button');
        b.type = 'button';
        b.dataset.stickerId = j.id;
        b.setAttribute('aria-label', 'Responder con mi sticker');
        b.className = 'rounded-xl p-1 transition-transform hover:scale-105 hover:bg-papel active:scale-95';
        b.innerHTML = '<img alt="" class="aspect-square w-full object-contain">';
        b.firstChild.src = j.url;
        gridMios.firstElementChild.after(b);
        form.querySelector('[data-mis-vacio]').classList.add('hidden');
        aviso('¡Sticker creado! Tócalo para responder con él.', 'ok');
      } catch (error) { aviso(error.message, 'error'); }
    });

    // Una sola vez: la foto tarda un poco en subir y un segundo toque la enviaría dos veces.
    // (Si comun.js sigue reduciendo la foto, detiene este envío y lo repite al terminar.)
    window.addEventListener('pageshow', function (e) {  // al volver atrás, la caja queda lista otra vez
      if (!e.persisted) return;
      enviando = false; enviar.disabled = false; enviar.textContent = 'Responder';
    });
    form.addEventListener('submit', function (e) {
      if (enviando) { e.preventDefault(); return; }
      enviando = true;
      enviar.disabled = true;
      enviar.textContent = foto.files.length ? 'Subiendo foto...' : 'Enviando...';
    });
  });
})();
