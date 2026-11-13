/* retos.js — cartel al instante cuando un amigo te reta a un juego, en cualquier página de UniVoz.
   /estado/ trae el reto más reciente que te espera (juegos/servicio.reto_para_cartel); estado.js lo pide
   al momento cuando llega el aviso por el websocket privado (o cada pocos segundos sin él) y lanza
   'univoz:estado'. Aquí se pinta el cartel con «Aceptar» y «Ahora no». Cerrarlo con la X no rechaza el reto:
   sigue en Juegos y en la campanita hasta que venza. */
(function () {
  const VISTOS = 'univoz:retos-cerrados';
  let actual = null;

  function cerrados() {
    try { return JSON.parse(sessionStorage.getItem(VISTOS) || '[]'); } catch (e) { return []; }
  }
  function marcarCerrado(id) {
    try { sessionStorage.setItem(VISTOS, JSON.stringify(cerrados().concat(id).slice(-30))); } catch (e) {}
  }
  function quitar() {
    const el = document.getElementById('uv-reto');
    if (el) el.remove();
    actual = null;
  }
  function sonar() {
    try {
      const a = new (window.AudioContext || window.webkitAudioContext)();
      [[660, 0], [880, .12], [1175, .24]].forEach(([f, t0]) => {
        const o = a.createOscillator(), g = a.createGain(), t = a.currentTime + t0;
        o.type = 'triangle'; o.frequency.value = f;
        g.gain.setValueAtTime(.0001, t); g.gain.exponentialRampToValueAtTime(.16, t + .015); g.gain.exponentialRampToValueAtTime(.0001, t + .22);
        o.connect(g).connect(a.destination); o.start(t); o.stop(t + .25);
      });
      setTimeout(() => a.close(), 800);
    } catch (e) {}
    try { navigator.vibrate && navigator.vibrate([60, 40, 60]); } catch (e) {}
  }
  const esc = (t) => String(t).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  function enviar(reto, que) {
    return fetch(`/juegos/partida/${reto.id}/${que}/`, {
      method: 'POST', headers: { 'X-CSRFToken': window.csrfToken ? csrfToken() : '', 'X-Requested-With': 'fetch' },
    }).then((r) => r.json().catch(() => ({}))).then((j) => ({ ok: !j.error, j }));
  }

  function mostrar(reto) {
    if (actual === reto.id) return;
    quitar();
    actual = reto.id;
    const foto = reto.avatar ? `<img src="${esc(reto.avatar)}" alt="">` : esc(reto.de.charAt(0).toUpperCase());
    const texto = reto.revancha ? 'quiere la revancha en <span class="whitespace-nowrap">0 mata 0</span>' : 'te retó a <span class="whitespace-nowrap">0 mata 0</span>';
    const el = document.createElement('div');
    el.id = 'uv-reto';
    el.className = 'uv-reto';
    el.setAttribute('role', 'alertdialog');
    el.setAttribute('aria-label', `${reto.de} te retó a un juego`);
    el.innerHTML = `
      <div class="uv-card uv-reto-caja">
        <button type="button" class="uv-reto-x" data-que="cerrar" aria-label="Cerrar (el reto sigue en Juegos)">
          <svg class="h-3.5 w-3.5" fill="none" stroke="currentColor" stroke-width="2.6" viewBox="0 0 24 24"><path stroke-linecap="round" d="M6 18L18 6M6 6l12 12"/></svg></button>
        <div class="flex items-center gap-3 pr-6">
          <span class="relative flex-shrink-0"><span class="uv-avatar h-12 w-12 text-lg">${foto}</span>
            <span class="uv-reto-control"><svg class="h-3.5 w-3.5" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" viewBox="0 0 24 24"><path d="M6 11h4M8 9v4m7-1h.01M18 10h.01M17.32 5H6.68a4 4 0 00-3.98 3.59l-.87 8.4A2.5 2.5 0 004.32 20c.88 0 1.68-.46 2.13-1.2L8 16h8l1.55 2.8A2.5 2.5 0 0019.68 20a2.5 2.5 0 002.49-3.01l-.87-8.4A4 4 0 0017.32 5z"/></svg></span></span>
          <p class="min-w-0 text-sm leading-snug"><b class="font-extrabold">${esc(reto.de)}</b> ${texto}</p>
        </div>
        <div class="mt-3 grid grid-cols-2 gap-2">
          <button type="button" class="uv-btn uv-btn-sm justify-center" data-que="rechazar">Ahora no</button>
          <button type="button" class="uv-btn uv-btn-tinta uv-btn-sm justify-center" data-que="aceptar">¡Aceptar!</button>
        </div>
      </div>`;
    el.addEventListener('click', (e) => {
      const b = e.target.closest('[data-que]');
      if (!b) return;
      const que = b.dataset.que;
      marcarCerrado(reto.id);
      if (que === 'cerrar') { quitar(); return; }
      el.querySelectorAll('button').forEach((x) => { x.disabled = true; });
      enviar(reto, que).then(({ ok, j }) => {
        quitar();
        if (que === 'aceptar') {
          if (ok) location.href = reto.url;
          else if (window.mostrarToast) mostrarToast(j.error || 'Ese reto ya no está disponible.');
        }
      }).catch(() => { quitar(); location.href = reto.url; });
    });
    document.body.appendChild(el);
    sonar();
  }

  document.addEventListener('univoz:estado', (e) => {
    const reto = e.detail && e.detail.reto;
    // En la propia partida (o en la portada de Juegos, que ya lo muestra) no hace falta el cartel
    const aqui = location.pathname === '/juegos/' || (reto && location.pathname === reto.url);
    if (!reto || aqui || cerrados().includes(reto.id)) {
      if (!reto || (actual && actual !== reto.id)) quitar();
      return;
    }
    mostrar(reto);
  });
})();
