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
  const tipo = f.querySelector('[data-ep-tipo]');
  const panelFoto = f.querySelector('[data-fondo-panel="foto"]');
  const miniatura = f.querySelector('[data-ep-miniatura]');
  const quitarBtn = f.querySelector('[data-ep-quitar]');
  const subir = f.querySelector('[data-ep-subir]');
  const subirTexto = f.querySelector('[data-ep-subir-texto]');
  const hayFoto = () => !miniatura.classList.contains('hidden');
  const aviso = (t, tipoAviso) => (window.mostrarToast ? mostrarToast(t, tipoAviso) : alert(t));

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
    const g = $('pagina'); quitar(g, ['uv-pag-', 'uv-pagpat-', 'uv-efecto-']);
    const efecto = val('efecto') || 'suave';
    if (tipo.value === 'foto' && hayFoto()) g.classList.add('uv-pag-foto');
    else g.classList.add('uv-pag-' + fondo, 'uv-pagpat-' + fpat);
    const capa = $('foto'); quitar(capa, ['uv-efecto-']); capa.classList.add('uv-efecto-' + efecto);
  }
  f.addEventListener('change', pintar);
  f.querySelector('[data-ep-original]').addEventListener('click', () => {
    for (const [n, v] of [['arriba', 'uni'], ['patron', 'puntos'], ['cuerpo', 'blanco'], ['fondo', 'papel'], ['fondo_patron', 'puntos']]) {
      const r = f.querySelector(`input[name="${n}"][value="${v}"]`); if (r) r.checked = true;
    }
    f.querySelector('input[name="juego"]').checked = false;
    const ef = f.querySelector('input[name="efecto"][value="suave"]'); if (ef) ef.checked = true;
    modo('color');
    pintar();
  });

  /* ---- Fondo: color o foto. La foto se sube al momento (pasa por el filtro en el servidor) y queda puesta.
     El color se guarda aparte (input fondo), así al volver a «Color» o quitar la foto se recupera el de antes. ---- */
  function modo(m) {
    tipo.value = m;
    f.querySelectorAll('[data-fondo-modo]').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.fondoModo === m)));
    f.querySelectorAll('[data-fondo-panel]').forEach((p) => p.classList.toggle('hidden', p.dataset.fondoPanel !== m));
  }
  f.querySelectorAll('[data-fondo-modo]').forEach((b) => b.addEventListener('click', () => {
    modo(b.dataset.fondoModo); pintar();
    if (b.dataset.fondoModo === 'foto' && !hayFoto()) subir.click();  // sin foto aún: que la elija
  }));

  function ponerFoto(url) {
    const css = url ? `url("${url}")` : '';
    $('foto-img').style.backgroundImage = css;
    miniatura.style.backgroundImage = css;
    miniatura.classList.toggle('hidden', !url);
    quitarBtn.classList.toggle('hidden', !url);
    subirTexto.textContent = url ? 'Cambiar foto' : 'Subir foto';
  }
  async function enviar(datos) {
    const r = await fetch(panelFoto.dataset.urlFoto, { method: 'POST', body: datos, credentials: 'same-origin',
      headers: { 'X-CSRFToken': csrfToken(), 'X-Requested-With': 'fetch' } });
    let j = {}; try { j = await r.json(); } catch (e) { /* respuesta rara */ }
    if (!r.ok || !j.ok) throw new Error(j.error || 'No se pudo guardar. Prueba de nuevo.');
    return j;
  }
  subir.addEventListener('change', async () => {
    const archivo = subir.files[0]; subir.value = '';
    if (!archivo) return;
    const texto = subirTexto.textContent;
    subirTexto.textContent = 'Revisando tu foto…'; subir.disabled = true;
    try {
      const reducida = window.comprimirImagen ? await comprimirImagen(archivo, 1920) : archivo;
      const datos = new FormData(); datos.append('foto', reducida);
      const j = await enviar(datos);
      ponerFoto(j.url); modo('foto'); pintar();
      aviso('Foto lista: ya es el fondo de tu página.');
    } catch (e) {
      subirTexto.textContent = texto; aviso(e.message, 'error');
    } finally { subir.disabled = false; }
  });
  quitarBtn.addEventListener('click', async () => {
    quitarBtn.disabled = true;
    try {
      const datos = new FormData(); datos.append('quitar', '1');
      await enviar(datos);
      ponerFoto(''); modo('color'); pintar();
      aviso('Quitaste la foto del fondo.');
    } catch (e) { aviso(e.message, 'error'); } finally { quitarBtn.disabled = false; }
  });
})();
