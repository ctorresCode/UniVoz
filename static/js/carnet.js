/* carnet.js — el carnet se voltea al tocar su código de barras: por detrás, un QR a su enlace de invitación
   (usuarios/carnet_qr.py). “Guardar imagen” arma una foto del carnet con el QR (1080×1350, para historias y
   WhatsApp): en el celular abre el menú de compartir; si no se puede, la descarga. */
(function () {
  const giro = document.getElementById('carnet-giro');
  const datos = document.getElementById('carnet-qr');
  if (!giro || !datos) return;
  const qr = JSON.parse(datos.textContent);
  const frente = giro.querySelector('.uv-carnet-frente');
  const reverso = giro.querySelector('.uv-carnet-reverso');

  function voltear() {
    // Si el reverso necesita más alto que el frente (carnet corto en el celular), el carnet crece para que quepa
    frente.style.minHeight = '';
    const falta = reverso.scrollHeight;
    if (falta > frente.offsetHeight) frente.style.minHeight = falta + 'px';
    const volteado = giro.classList.toggle('volteado');
    // Solo la cara visible se puede tocar y la lee el lector de pantalla
    reverso.toggleAttribute('inert', !volteado); reverso.setAttribute('aria-hidden', String(!volteado));
    frente.toggleAttribute('inert', volteado); frente.setAttribute('aria-hidden', String(volteado));
    try { navigator.vibrate && navigator.vibrate(12); } catch (e) {}
    const foco = (volteado ? reverso : frente).querySelector('[data-voltear-carnet]');
    setTimeout(() => foco && foco.focus({ preventScroll: true }), 380);
  }
  giro.addEventListener('click', (e) => {
    if (e.target.closest('[data-voltear-carnet]')) voltear();
    else if (e.target.closest('[data-guardar-carnet]')) guardar(e.target.closest('[data-guardar-carnet]'));
  });

  // ───────── La imagen para compartir ─────────
  const W = 1080, H = 1350, TINTA = '#0f1b3d';
  function redondo(c, x, y, w, h, r) {
    c.beginPath(); c.moveTo(x + r, y); c.arcTo(x + w, y, x + w, y + h, r); c.arcTo(x + w, y + h, x, y + h, r);
    c.arcTo(x, y + h, x, y, r); c.arcTo(x, y, x + w, y, r); c.closePath();
  }
  const cargar = (src) => new Promise((ok) => { const i = new Image(); i.onload = () => ok(i); i.onerror = () => ok(null); i.src = src; });

  async function dibujar() {
    try { await document.fonts.ready; } catch (e) {}
    const lienzo = document.createElement('canvas'); lienzo.width = W; lienzo.height = H;
    const c = lienzo.getContext('2d');
    const franja = reverso.querySelector('[data-color-carnet]');
    const color = (franja && getComputedStyle(franja).backgroundColor) || '#ffd23f';
    // Fondo de papel con puntitos
    c.fillStyle = '#f7f3ea'; c.fillRect(0, 0, W, H);
    c.fillStyle = 'rgba(15,27,61,.10)';
    for (let y = 18; y < H; y += 36) for (let x = 18; x < W; x += 36) { c.beginPath(); c.arc(x, y, 2.6, 0, 7); c.fill(); }
    // Tarjeta con sombra dura
    const X = 90, Y = 110, CW = W - 180, CH = H - 220;
    c.fillStyle = TINTA; redondo(c, X + 14, Y + 14, CW, CH, 48); c.fill();
    c.fillStyle = '#fff'; redondo(c, X, Y, CW, CH, 48); c.fill();
    c.save(); redondo(c, X, Y, CW, CH, 48); c.clip();
    c.fillStyle = color; c.fillRect(X, Y, CW, 150);
    c.restore();
    c.lineWidth = 6; c.strokeStyle = TINTA; redondo(c, X, Y, CW, CH, 48); c.stroke();
    c.beginPath(); c.moveTo(X, Y + 150); c.lineTo(X + CW, Y + 150); c.stroke();
    // “CARNET ESTUDIANTIL” y la marca
    c.font = '800 30px "Plus Jakarta Sans", sans-serif';
    const et = 'CARNET ESTUDIANTIL'; c.letterSpacing = '6px';
    const ew = c.measureText(et).width + 56;
    c.fillStyle = '#fff'; redondo(c, X + 40, Y + 46, ew, 60, 30); c.fill(); c.lineWidth = 5; c.stroke();
    c.fillStyle = TINTA; c.textBaseline = 'middle'; c.fillText(et, X + 68, Y + 78);
    c.letterSpacing = '0px';
    c.font = '800 48px "Bricolage Grotesque", sans-serif'; c.textAlign = 'right';
    c.fillStyle = '#1f5bff'; c.fillText('Voz', X + CW - 44, Y + 78);
    const wv = c.measureText('Voz').width; c.fillStyle = TINTA; c.fillText('Uni', X + CW - 44 - wv, Y + 78);
    c.textAlign = 'center';
    // El QR
    const n = qr.filas.length, lado = 560, mod = lado / (n + 4), qx = (W - lado) / 2, qy = Y + 210;
    c.fillStyle = TINTA; redondo(c, qx + 12, qy + 12, lado, lado, 36); c.fill();
    c.fillStyle = '#fff'; redondo(c, qx, qy, lado, lado, 36); c.fill(); c.lineWidth = 6; c.stroke();
    c.fillStyle = TINTA;
    qr.filas.forEach((fila, y) => { for (let x = 0; x < n; x++) if (fila[x] === '1') c.fillRect(qx + (x + 2) * mod, qy + (y + 2) * mod, Math.ceil(mod), Math.ceil(mod)); });
    const logo = await cargar('/static/img/icono-192.png');
    if (logo) {
      const L = 128, lx = W / 2 - L / 2, ly = qy + lado / 2 - L / 2;
      c.fillStyle = '#fff'; redondo(c, lx, ly, L, L, 26); c.fill(); c.lineWidth = 5; c.stroke();
      c.drawImage(logo, lx + 14, ly + 14, L - 28, L - 28);
    }
    // Nombre, universidad y llamada a la acción
    const nombre = document.querySelector('.uv-carnet-reverso .uv-titulo.text-2xl')?.textContent.trim() || '';
    const uni = reverso.querySelector('.uv-chip')?.textContent.trim() || '';
    c.fillStyle = TINTA; c.font = '800 76px "Bricolage Grotesque", sans-serif';
    c.fillText(nombre, W / 2, qy + lado + 100, CW - 80);
    if (uni) {
      c.font = '800 34px "Plus Jakarta Sans", sans-serif';
      const uw = c.measureText(uni).width + 50, ux = W / 2 - uw / 2, uy = qy + lado + 160;
      c.save(); c.translate(W / 2, uy + 28); c.rotate(-0.04); c.translate(-W / 2, -(uy + 28));
      c.fillStyle = color; redondo(c, ux, uy, uw, 56, 28); c.fill(); c.lineWidth = 5; c.stroke();
      c.fillStyle = TINTA; c.fillText(uni, W / 2, uy + 30); c.restore();
    }
    c.fillStyle = '#525d7d'; c.font = '700 34px "Plus Jakarta Sans", sans-serif';
    c.fillText('Escanéame y sígueme en UniVoz', W / 2, Y + CH - 52);
    c.fillStyle = TINTA; c.font = '800 34px "Plus Jakarta Sans", sans-serif';
    c.fillText(location.host.replace(/^www\./, ''), W / 2, H - 50);
    return lienzo;
  }

  async function guardar(boton) {
    boton.disabled = true;
    try {
      const lienzo = await dibujar();
      const blob = await new Promise((ok) => lienzo.toBlob(ok, 'image/png'));
      const archivo = new File([blob], 'carnet-univoz.png', { type: 'image/png' });
      if (navigator.canShare && navigator.canShare({ files: [archivo] })) {
        try { await navigator.share({ files: [archivo], title: 'Mi carnet de UniVoz' }); return; } catch (e) { if (e.name === 'AbortError') return; }
      }
      const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = 'carnet-univoz.png';
      document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 4000);
      if (window.mostrarToast) mostrarToast('Imagen guardada');
    } finally { boton.disabled = false; }
  }
  window.__dibujarCarnet = dibujar;  // pruebas
})();
