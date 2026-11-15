/* estilo-carnet.js — «Estilo del carnet» en Editar carnet (usuarios/templates/usuarios/partials/estilo_carnet.html):
   al tocar un color o un dibujito, la vista previa cambia al momento (las mismas clases que usa el carnet de verdad,
   ver usuarios/estilo_carnet.py). «Guardar estilo» envía el formulario. */
(function () {
  const f = document.getElementById('estilo');
  if (!f) return;
  const uni = f.dataset.uni || 'uv-uni-0';
  const oscuros = new Set((f.dataset.oscuros || '').split(','));
  const $ = (k) => f.querySelector(`[data-ep="${k}"]`);
  const val = (n) => (f.querySelector(`input[name="${n}"]:checked`) || {}).value;
  const quitar = (el, prefijos) => { if (el) [...el.classList].forEach((c) => { if (prefijos.some((p) => c.startsWith(p))) el.classList.remove(c); }); };

  function pintar() {
    const arriba = val('arriba'), patron = val('patron'), cuerpo = val('cuerpo'), fondo = val('fondo'), fpat = val('fondo_patron');
    const juego = f.querySelector('input[name="juego"]').checked, oscuro = oscuros.has(arriba);
    const a = $('arriba');
    if (a && !a.querySelector('img')) { quitar(a, ['uv-arriba-', 'uv-uni-']); a.classList.add(arriba === 'uni' ? uni : 'uv-arriba-' + arriba); }
    const p = $('patron'); if (p) p.className = `uv-pat uv-pat-${patron}${oscuro ? ' uv-pat-claro' : ''}`;
    const m = $('marca'); if (m) { m.classList.toggle('uv-marca-clara', oscuro); m.classList.toggle('text-tinta/10', !oscuro); }
    const c = $('carnet'); quitar(c, ['uv-cuerpo-']); c.classList.add('uv-cuerpo-' + cuerpo);
    const normales = ['bg-sol-claro', 'bg-azul-claro', 'bg-menta-claro'];
    f.querySelectorAll('[data-ep="num"]').forEach((n, i) => {
      quitar(n, ['uv-num-', 'uv-uni-', 'bg-sol-claro', 'bg-azul-claro', 'bg-menta-claro']);
      n.classList.add(juego ? (arriba === 'uni' ? uni : 'uv-num-' + arriba) : normales[i]);
    });
    const g = $('pagina'); quitar(g, ['uv-pag-', 'uv-pagpat-']); g.classList.add('uv-pag-' + fondo, 'uv-pagpat-' + fpat);
  }
  f.addEventListener('change', pintar);
  f.querySelector('[data-ep-original]').addEventListener('click', () => {
    for (const [n, v] of [['arriba', 'uni'], ['patron', 'puntos'], ['cuerpo', 'blanco'], ['fondo', 'papel'], ['fondo_patron', 'puntos']]) {
      const r = f.querySelector(`input[name="${n}"][value="${v}"]`); if (r) r.checked = true;
    }
    f.querySelector('input[name="juego"]').checked = false;
    pintar();
  });
})();
