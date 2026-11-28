/* menciones.js — autocompletar @usuario en hilos, comentarios e ideas.
   Funciona en cualquier <textarea data-menciones>: al escribir “@” y unas letras aparece una lista
   (con scroll) de quienes coinciden (/menciones/buscar/, ver usuarios/views.py buscar_mencion).
   Flechas + Enter/Tab o un toque para elegir; Escape la cierra. Al publicar, foro/menciones.py avisa
   a cada mencionado y convierte el @usuario en enlace a su carnet. */
(function () {
  'use strict';
  const URL_BUSCAR = '/menciones/buscar/';
  const TOKEN = /(?:^|[\s(¡¿"'“])@([\p{L}\p{N}_.+-]{0,30})$/u;  // “@ana” justo antes del cursor
  const cache = new Map();
  let campo = null, inicio = 0, consulta = '', personas = [], activo = 0, temporizador = null, pedido = 0;

  const lista = document.createElement('div');
  lista.id = 'menciones-lista';
  lista.setAttribute('role', 'listbox');
  lista.setAttribute('aria-label', 'Personas para mencionar');
  lista.className = 'uv-card-sm fixed z-[200] hidden max-h-60 w-72 max-w-[calc(100vw-1.5rem)] overflow-y-auto overscroll-contain p-1.5';
  document.body.appendChild(lista);

  function inicial(nombre) { return (nombre || '?').charAt(0).toUpperCase(); }
  function escapar(t) { return String(t).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]); }

  function cerrar() {
    lista.classList.add('hidden');
    if (campo) { campo.setAttribute('aria-expanded', 'false'); campo.removeAttribute('aria-activedescendant'); }
    personas = [];
  }

  function colocar() {
    if (!campo) return;
    const r = campo.getBoundingClientRect();
    const alto = Math.min(lista.scrollHeight || 240, 240);
    const abajo = window.innerHeight - r.bottom, arriba = r.top;
    const ancho = Math.min(Math.max(r.width, 260), 320, window.innerWidth - 24);
    lista.style.width = ancho + 'px';
    lista.style.left = Math.max(12, Math.min(r.left, window.innerWidth - ancho - 12)) + 'px';
    // Debajo del campo; si no cabe (p. ej. con el teclado del celular abierto), encima.
    if (abajo < alto + 12 && arriba > abajo) { lista.style.top = ''; lista.style.bottom = (window.innerHeight - r.top + 6) + 'px'; }
    else { lista.style.bottom = ''; lista.style.top = (r.bottom + 6) + 'px'; }
  }

  function pintar() {
    if (!campo) return;
    if (!personas.length) {
      if (!consulta) return cerrar();
      lista.innerHTML = '<p class="px-3 py-2.5 text-sm font-bold text-tinta-suave">Nadie se llama “' + escapar(consulta) + '”</p>';
    } else {
      lista.innerHTML = personas.map(function (p, i) {
        const foto = p.avatar ? '<img src="' + escapar(p.avatar) + '" alt="" loading="lazy">' : escapar(inicial(p.usuario));
        return '<div id="mencion-' + i + '" role="option" aria-selected="' + (i === activo) + '" data-indice="' + i + '"' +
          ' class="flex cursor-pointer items-center gap-2.5 rounded-xl px-2 py-1.5 ' + (i === activo ? 'bg-azul-claro' : 'hover:bg-papel') + '">' +
          '<span class="uv-avatar h-9 w-9 flex-shrink-0 text-sm">' + foto + '</span>' +
          '<span class="min-w-0 flex-1"><span class="block truncate text-sm font-extrabold">' + escapar(p.usuario) + '</span>' +
          '<span class="block truncate text-xs font-semibold text-tinta-suave">' + escapar(p.universidad || '@' + p.usuario.toLowerCase()) + '</span></span>' +
          (p.lo_sigo ? '<span class="flex-shrink-0 text-[10px] font-extrabold uppercase text-tinta-suave">Sigues</span>' : '') +
          '</div>';
      }).join('');
      campo.setAttribute('aria-activedescendant', 'mencion-' + activo);
    }
    lista.classList.remove('hidden');
    campo.setAttribute('aria-expanded', 'true');
    colocar();
    const elegido = lista.querySelector('[aria-selected="true"]');
    if (elegido) elegido.scrollIntoView({ block: 'nearest' });
  }

  async function buscar(q) {
    const n = ++pedido;
    let resultado = cache.get(q);
    if (!resultado) {
      try {
        const res = await fetch(URL_BUSCAR + '?q=' + encodeURIComponent(q), { headers: { 'X-Requested-With': 'XMLHttpRequest' } });
        if (!res.ok) return;
        resultado = (await res.json()).personas || [];
        cache.set(q, resultado);
      } catch (_) { return; }
    }
    if (n !== pedido || !campo) return;  // llegó tarde: ya se escribió otra cosa
    personas = resultado; activo = 0; pintar();
  }

  function revisar(el) {
    const antes = el.value.slice(0, el.selectionStart);
    const m = el.selectionStart === el.selectionEnd && antes.match(TOKEN);
    if (!m) { if (campo === el) cerrar(); return; }
    campo = el; consulta = m[1]; inicio = el.selectionStart - consulta.length - 1;
    clearTimeout(temporizador);
    temporizador = setTimeout(function () { buscar(consulta); }, cache.has(consulta) ? 0 : 140);
  }

  function elegir(i) {
    const p = personas[i];
    if (!p || !campo) return;
    const fin = campo.selectionStart;
    const texto = '@' + p.usuario + ' ';
    campo.setRangeText(texto, inicio, fin, 'end');
    campo.dispatchEvent(new Event('input', { bubbles: true }));  // contadores, autoajuste de alto...
    cerrar();
    campo.focus();
  }

  document.addEventListener('input', function (e) {
    if (e.target.matches && e.target.matches('textarea[data-menciones]')) revisar(e.target);
  });
  document.addEventListener('click', function (e) {
    if (e.target.matches && e.target.matches('textarea[data-menciones]')) revisar(e.target);
  });
  document.addEventListener('keydown', function (e) {
    if (lista.classList.contains('hidden') || e.target !== campo) return;
    // Con la lista abierta, estas teclas son suyas: Enter elige (no publica el hilo/comentario), Escape no cierra el modal.
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      if (!personas.length) return;
      e.preventDefault(); e.stopPropagation();
      activo = (activo + (e.key === 'ArrowDown' ? 1 : -1) + personas.length) % personas.length;
      pintar();
    } else if ((e.key === 'Enter' || e.key === 'Tab') && personas.length) {
      e.preventDefault(); e.stopPropagation();
      elegir(activo);
    } else if (e.key === 'Escape') {
      e.preventDefault(); e.stopPropagation();
      cerrar();
    }
  }, true);
  document.addEventListener('focusout', function (e) {
    if (e.target === campo) setTimeout(function () { if (document.activeElement !== campo) cerrar(); }, 150);
  });
  // Elegir con un toque/clic sin que el campo pierda el foco (y el teclado del celular siga abierto).
  lista.addEventListener('mousedown', function (e) { e.preventDefault(); });
  lista.addEventListener('click', function (e) {
    const fila = e.target.closest('[data-indice]');
    if (fila) elegir(Number(fila.dataset.indice));
  });
  window.addEventListener('resize', function () { if (!lista.classList.contains('hidden')) colocar(); });
  window.addEventListener('scroll', function () { if (!lista.classList.contains('hidden')) colocar(); }, true);
})();
