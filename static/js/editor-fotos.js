/*
 * Editor de fotos del chat (y creador de stickers).
 *
 *   const archivo = await EditorFotos.abrir(file, { modo: 'foto' });     // File editado o null si se cancela
 *   const sticker = await EditorFotos.abrir(file, { modo: 'sticker' });  // WebP/PNG cuadrado de 512 px
 *   const avatar = await EditorFotos.abrir(file, { modo: 'avatar' });    // JPEG cuadrado (encuadre), máx. 512 px
 *   const portada = await EditorFotos.abrir(file, { modo: 'portada' });  // JPEG 3:1 (encuadre), máx. 1600 px
 *
 * Los modos avatar y portada son solo de "encuadre": un recuadro con la forma final que se mueve
 * y se agranda para elegir qué parte de la foto se ve (más el botón Girar). Nada de dibujos ni filtros.
 *
 * Con { dentroDe: elemento } se abre como ventana dentro de ese elemento (p. ej. el recuadro del
 * chat, que debe tener position: relative); sin él, ocupa toda la pantalla.
 *
 * Herramientas: recortar y girar, dibujar, texto, filtros y (en modo sticker) borrador, que deja
 * transparente lo que se pinta. Todo ocurre en el navegador: al servidor solo llega el resultado.
 *
 * Cómo funciona: `base` es la foto ya recortada/girada. Encima se guardan las operaciones
 * (`ops`: trazos y textos) en coordenadas relativas (0..1), así se pintan igual en la vista
 * previa (tamaño de pantalla) y al exportar (resolución completa). Los filtros se aplican solo
 * a la foto, no a lo dibujado. Al aplicar un recorte, todo se "hornea" en una nueva base.
 */
(function () {
  'use strict';

  var MAX_LADO = { foto: 1600, sticker: 1024, avatar: 2048, portada: 2400 };
  var LADO_STICKER = 512;
  // Encuadre de la foto de perfil y la portada: forma del recuadro, tamaño final y textos.
  var ENCUADRE = {
    avatar: { proporcion: 1, ancho: 512, titulo: 'Ajustar foto', radio: '30%' },
    portada: { proporcion: 3, ancho: 1600, titulo: 'Ajustar portada', radio: '0' },
  };
  var COLORES = ['#ffffff', '#0f1b3d', '#ffd23f', '#ff5a4e', '#1f5bff', '#20c88c', '#8f7cff', '#3cb4ff'];
  var FUENTE = '"Bricolage Grotesque", "Plus Jakarta Sans", sans-serif';
  var PRESETS = [
    ['original', 'Original'], ['bn', 'B/N'], ['sepia', 'Sepia'], ['calido', 'Cálido'],
    ['frio', 'Frío'], ['vivido', 'Vívido'], ['suave', 'Suave'],
  ];
  var ICONOS = {
    recortar: '<path d="M6 2v14a2 2 0 002 2h14M2 6h14a2 2 0 012 2v14"/>',
    dibujar: '<path d="M12 20h9M16.5 3.5a2.1 2.1 0 013 3L7 19l-4 1 1-4z"/>',
    texto: '<path d="M4 7V4h16v3M9 20h6M12 4v16"/>',
    filtros: '<circle cx="12" cy="12" r="9"/><path d="M12 3a9 9 0 000 18z" fill="currentColor"/>',
    borrador: '<path d="M20 20H9L4 15a2 2 0 010-2.8l9.2-9.2a2 2 0 012.8 0l4.6 4.6a2 2 0 010 2.8L13 18M8 11l6 6"/>',
  };

  // ---------------------------------------------------------------- utilidades de imagen

  function lienzo(ancho, alto) {
    var c = document.createElement('canvas');
    c.width = Math.max(1, Math.round(ancho));
    c.height = Math.max(1, Math.round(alto));
    return c;
  }

  async function cargarImagen(archivo, maxLado) {
    var bitmap;
    try { bitmap = await createImageBitmap(archivo, { imageOrientation: 'from-image' }); }
    catch (e) { bitmap = await createImageBitmap(archivo); }
    var escala = Math.min(1, maxLado / Math.max(bitmap.width, bitmap.height));
    var c = lienzo(bitmap.width * escala, bitmap.height * escala);
    c.getContext('2d').drawImage(bitmap, 0, 0, c.width, c.height);
    if (bitmap.close) bitmap.close();
    return c;
  }

  function copiar(origen, ancho, alto) {
    var c = lienzo(ancho || origen.width, alto || origen.height);
    c.getContext('2d').drawImage(origen, 0, 0, c.width, c.height);
    return c;
  }

  // Filtros píxel a píxel (ctx.filter no existe en todos los navegadores, p. ej. Safari antiguo).
  function filtroActivo(f) {
    return f.preset !== 'original' || f.brillo || f.contraste || f.saturacion;
  }

  function aplicarFiltro(origen, f) {
    var c = copiar(origen);
    if (!filtroActivo(f)) return c;
    var ctx = c.getContext('2d');
    var datos = ctx.getImageData(0, 0, c.width, c.height);
    var p = datos.data;
    var brillo = f.brillo * 1.0;
    var contraste = f.contraste, sat = 1 + f.saturacion / 100;
    if (f.preset === 'vivido') { sat *= 1.35; contraste += 12; }
    if (f.preset === 'suave') { sat *= 0.8; contraste -= 18; brillo += 12; }
    var C = contraste * 1.28;
    var factor = (259 * (C + 255)) / (255 * (259 - C));
    for (var i = 0; i < p.length; i += 4) {
      var r = p[i], g = p[i + 1], b = p[i + 2];
      if (f.preset === 'bn') {
        r = g = b = 0.299 * r + 0.587 * g + 0.114 * b;
      } else if (f.preset === 'sepia') {
        var r0 = r, g0 = g, b0 = b;
        r = 0.393 * r0 + 0.769 * g0 + 0.189 * b0;
        g = 0.349 * r0 + 0.686 * g0 + 0.168 * b0;
        b = 0.272 * r0 + 0.534 * g0 + 0.131 * b0;
      } else if (f.preset === 'calido') {
        r = r * 1.08 + 12; b = b * 0.88;
      } else if (f.preset === 'frio') {
        r = r * 0.9; b = b * 1.08 + 14;
      }
      if (sat !== 1) {
        var gris = 0.299 * r + 0.587 * g + 0.114 * b;
        r = gris + (r - gris) * sat; g = gris + (g - gris) * sat; b = gris + (b - gris) * sat;
      }
      if (C) { r = factor * (r - 128) + 128; g = factor * (g - 128) + 128; b = factor * (b - 128) + 128; }
      if (brillo) { r += brillo; g += brillo; b += brillo; }
      p[i] = r; p[i + 1] = g; p[i + 2] = b;  // Uint8ClampedArray recorta a 0..255 solo
    }
    ctx.putImageData(datos, 0, 0);
    return c;
  }

  function colorTema(variable, respaldo) {
    return getComputedStyle(document.documentElement).getPropertyValue(variable).trim() || respaldo;
  }

  function colorContraste(color) {
    var n = parseInt(color.slice(1), 16);
    var luz = 0.299 * (n >> 16) + 0.587 * ((n >> 8) & 255) + 0.114 * (n & 255);
    return luz > 150 ? '#0f1b3d' : '#ffffff';
  }

  // Pinta foto (ya filtrada) + trazos + textos sobre ctx, ocupando ancho×alto.
  function componer(ctx, foto, ops, ancho, alto, cajas) {
    ctx.clearRect(0, 0, ancho, alto);
    ctx.drawImage(foto, 0, 0, ancho, alto);
    var lado = Math.min(ancho, alto);
    ops.forEach(function (op) {
      if (op.tipo !== 'trazo' || !op.puntos.length) return;
      ctx.save();
      ctx.globalCompositeOperation = op.modo === 'borrar' ? 'destination-out' : 'source-over';
      ctx.strokeStyle = op.color;
      ctx.fillStyle = op.color;
      ctx.lineWidth = op.grosor * lado;
      ctx.lineCap = 'round';
      ctx.lineJoin = 'round';
      ctx.beginPath();
      var pts = op.puntos;
      ctx.moveTo(pts[0][0] * ancho, pts[0][1] * alto);
      if (pts.length === 1) {
        ctx.arc(pts[0][0] * ancho, pts[0][1] * alto, ctx.lineWidth / 2, 0, Math.PI * 2);
        ctx.fill();
      } else {
        for (var i = 1; i < pts.length - 1; i++) {
          var mx = (pts[i][0] + pts[i + 1][0]) / 2, my = (pts[i][1] + pts[i + 1][1]) / 2;
          ctx.quadraticCurveTo(pts[i][0] * ancho, pts[i][1] * alto, mx * ancho, my * alto);
        }
        var u = pts[pts.length - 1];
        ctx.lineTo(u[0] * ancho, u[1] * alto);
        ctx.stroke();
      }
      ctx.restore();
    });
    ops.forEach(function (op) {
      if (op.tipo !== 'texto' || !op.texto) return;
      var px = Math.max(8, op.tam * lado);
      ctx.save();
      ctx.font = '800 ' + px + 'px ' + FUENTE;
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.lineJoin = 'round';
      ctx.lineWidth = px * 0.2;
      ctx.strokeStyle = colorContraste(op.color);
      var x = op.x * ancho, y = op.y * alto;
      ctx.strokeText(op.texto, x, y);
      ctx.fillStyle = op.color;
      ctx.fillText(op.texto, x, y);
      if (cajas) {
        var w = ctx.measureText(op.texto).width + px * 0.4;
        cajas.push({ op: op, x: x - w / 2, y: y - px * 0.7, w: w, h: px * 1.4 });
      }
      ctx.restore();
    });
  }

  // ---------------------------------------------------------------- interfaz

  function el(html) {
    var t = document.createElement('template');
    t.innerHTML = html.trim();
    return t.content.firstChild;
  }

  function icono(nombre) {
    return '<svg class="h-5 w-5" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" viewBox="0 0 24 24" aria-hidden="true">' + ICONOS[nombre] + '</svg>';
  }

  function abrir(archivo, opciones) {
    opciones = opciones || {};
    var modo = ['sticker', 'avatar', 'portada'].indexOf(opciones.modo) >= 0 ? opciones.modo : 'foto';
    return new Promise(function (resolver) {
      iniciar(archivo, modo, resolver, opciones.dentroDe || null).catch(function () {
        if (window.mostrarToast) mostrarToast('No se pudo abrir la imagen en el editor.', 'error');
        resolver(null);
      });
    });
  }

  async function iniciar(archivo, modo, resolver, dentroDe) {
    var base = await cargarImagen(archivo, MAX_LADO[modo]);
    // La fuente de los textos debe estar cargada antes de pintarlos en el lienzo.
    if (document.fonts && document.fonts.load) { try { await document.fonts.load('800 40px "Bricolage Grotesque"'); } catch (e) { /* se usa la de respaldo */ } }
    var ops = [];
    var filtro = { preset: 'original', brillo: 0, contraste: 0, saturacion: 0 };
    var encuadre = ENCUADRE[modo] || null;
    var herramienta = (modo === 'sticker' || encuadre) ? 'recortar' : 'dibujar';
    var color = modo === 'sticker' ? '#ffffff' : '#ffd23f';
    var grosor = 0.012;       // relativo al lado menor de la foto
    var grosorBorrador = 0.05;
    var textoSel = null;      // texto seleccionado para editar/mover
    var cajas = [];           // posiciones de los textos en la vista previa (para tocarlos)
    var recorte = null;       // {x, y, w, h} relativo, solo en la herramienta de recortar
    var proporcion = encuadre ? encuadre.proporcion : (modo === 'sticker' ? 1 : 0);  // 0 = libre
    var giro = 0;             // giro pendiente (0, 90, 180, 270) mientras se recorta
    var previa = null, previaFiltrada = null, vistaPlana = null;

    var raiz = el(
      (dentroDe
        ? '<div class="absolute inset-0 z-40 flex select-none bg-noche/45 p-2 sm:p-3">' +
          '<div data-tarjeta class="flex min-h-0 w-full flex-col overflow-hidden rounded-2xl border-2 border-tinta bg-papel text-tinta shadow-[4px_4px_0_var(--color-sombra)]" role="dialog" aria-modal="true" aria-label="Editor de fotos" style="opacity:0;transform:scale(.97);transition:opacity .15s ease,transform .15s ease">'
        : encuadre
        // Foto de perfil y portada: ventana centrada (modal) sobre la página oscurecida, no a pantalla completa.
        ? '<div class="fixed inset-0 z-[100000] flex select-none items-center justify-center bg-black/55 p-3 sm:p-6">' +
          '<div data-tarjeta class="flex w-full flex-col overflow-hidden rounded-2xl border-2 border-tinta bg-papel text-tinta shadow-[4px_4px_0_var(--color-sombra)] ' +
            (modo === 'avatar' ? 'h-[min(560px,86dvh)] max-w-md' : 'h-[min(460px,86dvh)] max-w-2xl') +
          '" role="dialog" aria-modal="true" aria-label="' + encuadre.titulo + '" style="opacity:0;transform:scale(.97);transition:opacity .15s ease,transform .15s ease">'
        : '<div class="fixed inset-0 z-[100000] flex select-none bg-papel"><div data-tarjeta class="flex min-h-0 w-full flex-col text-tinta" role="dialog" aria-modal="true" aria-label="Editor de fotos">') +
        '<div class="flex items-center gap-2 px-3 py-3">' +
          '<button type="button" data-editor-accion="cancelar" class="rounded-full px-3 py-2 text-sm font-extrabold hover:bg-tinta/10">Cancelar</button>' +
          '<span class="min-w-0 flex-1 truncate text-center text-sm font-extrabold">' + (encuadre ? encuadre.titulo : modo === 'sticker' ? 'Sticker' : 'Editar foto') + '</span>' +
          '<button type="button" data-editor-accion="deshacer" class="rounded-full p-2 hover:bg-tinta/10 disabled:opacity-30" aria-label="Deshacer" title="Deshacer">' +
            '<svg class="h-5 w-5" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M9 14l-4 -4l4 -4 M5 10h11a4 4 0 1 1 0 8h-1"/></svg>' +
          '</button>' +
          '<button type="button" data-editor-accion="listo" class="uv-btn uv-btn-azul uv-btn-sm">' + (modo === 'sticker' ? 'Guardar' : 'Listo') + '</button>' +
        '</div>' +
        '<div data-escenario class="relative flex min-h-0 flex-1 items-center justify-center overflow-hidden px-3">' +
          '<canvas data-lienzo class="max-h-full max-w-full touch-none rounded-lg" style="touch-action:none"></canvas>' +
          '<div data-recorte class="absolute hidden touch-none" style="touch-action:none;box-shadow:0 0 0 9999px rgba(3,5,12,.6);outline:2px solid #fff">' +
            '<span data-asa="nw" class="absolute -left-2 -top-2 h-5 w-5 rounded-full border-2 border-noche bg-white"></span>' +
            '<span data-asa="ne" class="absolute -right-2 -top-2 h-5 w-5 rounded-full border-2 border-noche bg-white"></span>' +
            '<span data-asa="sw" class="absolute -bottom-2 -left-2 h-5 w-5 rounded-full border-2 border-noche bg-white"></span>' +
            '<span data-asa="se" class="absolute -bottom-2 -right-2 h-5 w-5 rounded-full border-2 border-noche bg-white"></span>' +
          '</div>' +
        '</div>' +
        '<div data-panel class="min-h-[64px] px-3 pt-3"></div>' +
        '<div data-herramientas class="flex justify-center gap-1 px-2 pb-[max(env(safe-area-inset-bottom),12px)] pt-2"></div>' +
      '</div></div>'
    );
    var $ = function (sel) { return raiz.querySelector(sel); };
    var canvas = $('[data-lienzo]');
    var ctx = canvas.getContext('2d');
    if (modo === 'sticker') {
      // Cuadritos debajo: así se ve qué partes del sticker quedan transparentes.
      var oscuro = document.documentElement.dataset.tema === 'oscuro';
      canvas.style.background = 'repeating-conic-gradient(' + (oscuro ? '#3a4570 0% 25%, #263056' : '#e4dccb 0% 25%, #ffffff') + ' 0% 50%) 50% / 18px 18px';
    }
    var escenario = $('[data-escenario]');
    var cajaRecorte = $('[data-recorte]');
    var panel = $('[data-panel]');
    var barra = $('[data-herramientas]');
    var btnDeshacer = $('[data-editor-accion="deshacer"]');

    var herramientas = encuadre ? []
      : modo === 'sticker'
      ? [['recortar', 'Recortar'], ['borrador', 'Borrador'], ['dibujar', 'Dibujar'], ['texto', 'Texto'], ['filtros', 'Filtros']]
      : [['recortar', 'Recortar'], ['dibujar', 'Dibujar'], ['texto', 'Texto'], ['filtros', 'Filtros']];
    if (encuadre) {
      // Solo encuadre: el recuadro tiene la forma final (la foto de perfil es un cuadrado redondeado)
      // y no hay nada que deshacer.
      cajaRecorte.style.borderRadius = encuadre.radio;
      btnDeshacer.classList.add('invisible');
    }
    herramientas.forEach(function (h) {
      barra.appendChild(el(
        '<button type="button" data-herramienta="' + h[0] + '" class="flex min-w-[64px] flex-col items-center gap-1 rounded-2xl px-2 py-2 text-[11px] font-extrabold text-tinta-suave">' +
          icono(h[0]) + '<span>' + h[1] + '</span></button>'
      ));
    });

    (dentroDe || document.body).appendChild(raiz);
    var overflowAnterior = document.documentElement.style.overflow;
    if (!dentroDe) document.documentElement.style.overflow = 'hidden';
    var tarjeta = $('[data-tarjeta]');
    requestAnimationFrame(function () { tarjeta.style.opacity = '1'; tarjeta.style.transform = 'none'; });
    // El recuadro de recorte se coloca con medidas en pantalla: se recoloca al terminar la animación.
    tarjeta.addEventListener('transitionend', function () { pintar(); }, { once: true });

    // ------------------------------------------------------------ vista previa

    function medidas(ancho, alto) {
      // clientWidth/Height no cambian con la animación de entrada (transform), getBoundingClientRect sí.
      // En el encuadre se deja aire alrededor para que las asas de las esquinas nunca queden cortadas.
      var margen = encuadre ? 32 : 0;
      var maxW = Math.max(50, escenario.clientWidth - 24 - margen), maxH = Math.max(50, escenario.clientHeight - 8 - margen);
      var escala = Math.min(maxW / ancho, maxH / alto);
      return { w: Math.floor(ancho * escala), h: Math.floor(alto * escala) };
    }

    function prepararPrevia() {
      var m = medidas(base.width, base.height);
      var dpr = Math.min(window.devicePixelRatio || 1, 2);
      canvas.style.width = m.w + 'px';
      canvas.style.height = m.h + 'px';
      canvas.width = Math.round(m.w * dpr);
      canvas.height = Math.round(m.h * dpr);
      previa = copiar(base, canvas.width, canvas.height);
      previaFiltrada = aplicarFiltro(previa, filtro);
    }

    var pendiente = false;
    function pintar() {
      if (pendiente) return;
      pendiente = true;
      requestAnimationFrame(function () {
        pendiente = false;
        if (herramienta === 'recortar') { pintarRecorte(); return; }
        cajas = [];
        componer(ctx, previaFiltrada, ops, canvas.width, canvas.height, cajas);
        if (textoSel) {
          var c = cajas.filter(function (k) { return k.op === textoSel; })[0];
          if (c) {
            ctx.save();
            ctx.setLineDash([6, 5]);
            ctx.lineWidth = 2;
            ctx.strokeStyle = colorTema('--color-tinta', '#0f1b3d');
            ctx.strokeRect(c.x, c.y, c.w, c.h);
            ctx.restore();
          }
        }
        btnDeshacer.disabled = !ops.length;
      });
    }

    function refiltrar() {
      previaFiltrada = aplicarFiltro(previa, filtro);
      pintar();
    }

    // ------------------------------------------------------------ recortar y girar

    function imagenPlana(ancho, alto) {
      // Foto + filtros + dibujos + textos, a la resolución pedida.
      var foto = aplicarFiltro(ancho === base.width ? base : copiar(base, ancho, alto), filtro);
      var c = lienzo(ancho, alto);
      componer(c.getContext('2d'), foto, ops, ancho, alto);
      return c;
    }

    function girada(origen, grados) {
      if (!grados) return origen;
      var vertical = grados % 180 !== 0;
      var c = lienzo(vertical ? origen.height : origen.width, vertical ? origen.width : origen.height);
      var g = c.getContext('2d');
      g.translate(c.width / 2, c.height / 2);
      g.rotate(grados * Math.PI / 180);
      g.drawImage(origen, -origen.width / 2, -origen.height / 2);
      return c;
    }

    function recorteInicial(ancho, alto) {
      if (!proporcion) return { x: 0, y: 0, w: 1, h: 1 };
      // El mayor rectángulo centrado con la proporción pedida (en píxeles, luego relativo).
      var w = ancho, h = ancho / proporcion;
      if (h > alto) { h = alto; w = alto * proporcion; }
      return { x: (ancho - w) / 2 / ancho, y: (alto - h) / 2 / alto, w: w / ancho, h: h / alto };
    }

    function entrarRecorte() {
      vistaPlana = imagenPlana(base.width, base.height);
      giro = 0;
      mostrarVistaRecorte(true);
    }

    function mostrarVistaRecorte(reiniciar) {
      var vista = girada(vistaPlana, giro);
      var m = medidas(vista.width, vista.height);
      var dpr = Math.min(window.devicePixelRatio || 1, 2);
      canvas.style.width = m.w + 'px';
      canvas.style.height = m.h + 'px';
      canvas.width = Math.round(m.w * dpr);
      canvas.height = Math.round(m.h * dpr);
      canvas._vista = vista;
      if (reiniciar || !recorte) recorte = recorteInicial(vista.width, vista.height);
      pintar();
    }

    function pintarRecorte() {
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      ctx.drawImage(canvas._vista, 0, 0, canvas.width, canvas.height);
      var rc = canvas.getBoundingClientRect(), re = escenario.getBoundingClientRect();
      cajaRecorte.classList.remove('hidden');
      cajaRecorte.style.left = (rc.left - re.left + recorte.x * rc.width) + 'px';
      cajaRecorte.style.top = (rc.top - re.top + recorte.y * rc.height) + 'px';
      cajaRecorte.style.width = (recorte.w * rc.width) + 'px';
      cajaRecorte.style.height = (recorte.h * rc.height) + 'px';
      btnDeshacer.disabled = true;  // al recortar se deshace con "Cancelar" o cambiando de herramienta
    }

    function aplicarRecorte() {
      var vista = girada(vistaPlana, giro);
      var sx = Math.round(recorte.x * vista.width), sy = Math.round(recorte.y * vista.height);
      var sw = Math.max(1, Math.round(recorte.w * vista.width)), sh = Math.max(1, Math.round(recorte.h * vista.height));
      var nueva = lienzo(sw, sh);
      nueva.getContext('2d').drawImage(vista, sx, sy, sw, sh, 0, 0, sw, sh);
      var cambio = giro || recorte.x || recorte.y || recorte.w < 0.999 || recorte.h < 0.999;
      if (cambio) {
        // Lo dibujado y los filtros quedan "horneados" en la nueva foto.
        base = nueva;
        ops = [];
        textoSel = null;
        filtro = { preset: 'original', brillo: 0, contraste: 0, saturacion: 0 };
      }
      vistaPlana = null;
      cajaRecorte.classList.add('hidden');
      prepararPrevia();
    }

    var arrastreRecorte = null;
    cajaRecorte.addEventListener('pointerdown', function (e) {
      e.preventDefault();
      cajaRecorte.setPointerCapture(e.pointerId);
      arrastreRecorte = { asa: e.target.dataset.asa || 'mover', x: e.clientX, y: e.clientY, inicio: Object.assign({}, recorte) };
    });
    cajaRecorte.addEventListener('pointermove', function (e) {
      if (!arrastreRecorte) return;
      var rc = canvas.getBoundingClientRect();
      var dx = (e.clientX - arrastreRecorte.x) / rc.width, dy = (e.clientY - arrastreRecorte.y) / rc.height;
      var i = arrastreRecorte.inicio, minimo = 0.08;
      var r = Object.assign({}, i);
      if (arrastreRecorte.asa === 'mover') {
        r.x = Math.min(Math.max(0, i.x + dx), 1 - i.w);
        r.y = Math.min(Math.max(0, i.y + dy), 1 - i.h);
      } else {
        var izq = arrastreRecorte.asa.indexOf('w') >= 0, arriba = arrastreRecorte.asa.indexOf('n') >= 0;
        var x1 = i.x, y1 = i.y, x2 = i.x + i.w, y2 = i.y + i.h;
        if (izq) x1 = Math.min(Math.max(0, x1 + dx), x2 - minimo); else x2 = Math.max(Math.min(1, x2 + dx), x1 + minimo);
        if (arriba) y1 = Math.min(Math.max(0, y1 + dy), y2 - minimo); else y2 = Math.max(Math.min(1, y2 + dy), y1 + minimo);
        r = { x: x1, y: y1, w: x2 - x1, h: y2 - y1 };
        if (proporcion) {
          // Mantener la proporción (en píxeles reales de la vista).
          var relacion = proporcion * canvas.height / canvas.width;
          var w = r.w, h = w / relacion;
          if (h > r.h) { h = r.h; w = h * relacion; }
          if (izq) r.x = x2 - w;
          if (arriba) r.y = y2 - h;
          r.w = w; r.h = h;
          if (r.x < 0 || r.y < 0 || r.x + r.w > 1.0001 || r.y + r.h > 1.0001) return;
        }
      }
      recorte = r;
      pintar();
    });
    cajaRecorte.addEventListener('pointerup', function () { arrastreRecorte = null; });
    cajaRecorte.addEventListener('pointercancel', function () { arrastreRecorte = null; });

    // ------------------------------------------------------------ dibujar, borrar y mover textos

    var trazo = null, arrastreTexto = null;

    function punto(e) {
      var r = canvas.getBoundingClientRect();
      return [Math.min(Math.max((e.clientX - r.left) / r.width, 0), 1), Math.min(Math.max((e.clientY - r.top) / r.height, 0), 1)];
    }

    function textoEn(e) {
      var r = canvas.getBoundingClientRect();
      var x = (e.clientX - r.left) * canvas.width / r.width, y = (e.clientY - r.top) * canvas.height / r.height;
      for (var i = cajas.length - 1; i >= 0; i--) {
        var c = cajas[i];
        if (x >= c.x && x <= c.x + c.w && y >= c.y && y <= c.y + c.h) return c.op;
      }
      return null;
    }

    canvas.addEventListener('pointerdown', function (e) {
      if (herramienta === 'recortar') return;
      e.preventDefault();
      canvas.setPointerCapture(e.pointerId);
      var tocado = textoEn(e);
      if (tocado && (herramienta === 'texto' || herramienta === 'dibujar' || herramienta === 'filtros')) {
        // Los textos se pueden mover desde cualquier herramienta menos el borrador.
        textoSel = tocado;
        var p = punto(e);
        arrastreTexto = { op: tocado, dx: tocado.x - p[0], dy: tocado.y - p[1], movido: false };
        if (herramienta !== 'texto') elegirHerramienta('texto');
        else mostrarPanel();
        pintar();
        return;
      }
      if (herramienta === 'dibujar' || herramienta === 'borrador') {
        trazo = {
          tipo: 'trazo', modo: herramienta === 'borrador' ? 'borrar' : 'pintar', color: color,
          grosor: herramienta === 'borrador' ? grosorBorrador : grosor, puntos: [punto(e)],
        };
        ops.push(trazo);
        pintar();
      } else if (herramienta === 'texto' && textoSel) {
        textoSel = null;
        mostrarPanel();
        pintar();
      }
    });
    canvas.addEventListener('pointermove', function (e) {
      if (trazo) {
        var p = punto(e), u = trazo.puntos[trazo.puntos.length - 1];
        if (Math.abs(p[0] - u[0]) + Math.abs(p[1] - u[1]) > 0.002) { trazo.puntos.push(p); pintar(); }
      } else if (arrastreTexto) {
        var q = punto(e);
        arrastreTexto.op.x = Math.min(Math.max(q[0] + arrastreTexto.dx, 0.02), 0.98);
        arrastreTexto.op.y = Math.min(Math.max(q[1] + arrastreTexto.dy, 0.02), 0.98);
        arrastreTexto.movido = true;
        pintar();
      }
    });
    function soltar() { trazo = null; arrastreTexto = null; }
    canvas.addEventListener('pointerup', soltar);
    canvas.addEventListener('pointercancel', soltar);

    // ------------------------------------------------------------ paneles de cada herramienta

    function filaColores() {
      return '<div class="flex flex-wrap items-center justify-center gap-1.5 sm:gap-2">' + COLORES.map(function (c) {
        var activo = c === color;
        return '<button type="button" data-color="' + c + '" aria-label="Color" class="h-7 w-7 rounded-full border-2 sm:h-8 sm:w-8 ' +
          (activo ? 'border-tinta ring-2 ring-tinta ring-offset-2 ring-offset-papel' : 'border-tinta/25') + '" style="background:' + c + '"></button>';
      }).join('') + '</div>';
    }

    function deslizador(nombre, etiqueta, valor, min, max, paso) {
      return '<label class="flex items-center gap-3 text-xs font-extrabold text-tinta-suave"><span class="w-20 shrink-0">' + etiqueta + '</span>' +
        '<input type="range" data-rango="' + nombre + '" min="' + min + '" max="' + max + '" step="' + (paso || 1) + '" value="' + valor + '" class="flex-1 accent-azul"></label>';
    }

    function mostrarPanel() {
      var html = '';
      if (herramienta === 'recortar' && encuadre) {
        html = '<p class="text-center text-xs font-bold text-tinta-suave">Mueve el recuadro y agrándalo desde las esquinas para elegir qué se ve.</p>' +
          '<div class="mt-2 flex justify-center">' +
          '<button type="button" data-girar class="flex items-center gap-1.5 rounded-full border-2 border-tinta/25 px-3 py-1.5 text-xs font-extrabold">' +
            '<svg class="h-4 w-4" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4.05 11a8 8 0 1 1 .5 4m-.5 5v-5h5"/></svg>Girar</button>' +
          '</div>';
      } else if (herramienta === 'recortar') {
        var opcionesProp = modo === 'sticker' ? [] : [[0, 'Libre'], [1, '1:1'], [4 / 3, '4:3'], [16 / 9, '16:9']];
        html = '<div class="flex flex-wrap items-center justify-center gap-2">' +
          '<button type="button" data-girar class="flex items-center gap-1.5 rounded-full border-2 border-tinta/25 px-3 py-1.5 text-xs font-extrabold">' +
            '<svg class="h-4 w-4" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4.05 11a8 8 0 1 1 .5 4m-.5 5v-5h5"/></svg>Girar</button>' +
          opcionesProp.map(function (o) {
            var activo = Math.abs(o[0] - proporcion) < 0.001;
            return '<button type="button" data-proporcion="' + o[0] + '" class="rounded-full border-2 px-3 py-1.5 text-xs font-extrabold ' +
              (activo ? 'border-sol bg-sol text-noche' : 'border-tinta/25') + '">' + o[1] + '</button>';
          }).join('') +
          '<button type="button" data-aplicar-recorte class="rounded-full border-2 border-sol bg-sol px-3 py-1.5 text-xs font-extrabold text-noche">Aplicar</button>' +
        '</div>';
      } else if (herramienta === 'dibujar') {
        html = filaColores() + '<div class="mx-auto mt-3 max-w-sm">' + deslizador('grosor', 'Grosor', Math.round(grosor * 1000), 3, 60) + '</div>';
      } else if (herramienta === 'borrador') {
        html = '<p class="text-center text-xs font-bold text-tinta-suave">Pasa el dedo por lo que quieras quitar del sticker.</p>' +
          '<div class="mx-auto mt-2 max-w-sm">' + deslizador('grosor-borrador', 'Tamaño', Math.round(grosorBorrador * 1000), 10, 150) + '</div>';
      } else if (herramienta === 'texto') {
        html = '<div class="mx-auto flex max-w-md items-center gap-2">' +
            '<input type="text" data-texto maxlength="60" placeholder="Escribe aquí..." autocomplete="off" class="min-w-0 flex-1 rounded-full border-2 border-tinta/25 bg-tinta/10 px-4 py-2 text-sm font-bold text-tinta placeholder-tinta/50 outline-none focus:border-azul focus:ring-0">' +
            (textoSel
              ? '<button type="button" data-borrar-texto class="rounded-full border-2 border-coral px-3 py-2 text-xs font-extrabold text-coral">Quitar</button>'
              : '<button type="button" data-anadir-texto class="rounded-full border-2 border-sol bg-sol px-3 py-2 text-xs font-extrabold text-noche">Añadir</button>') +
          '</div>' +
          '<div class="mt-3">' + filaColores() + '</div>' +
          (textoSel ? '<div class="mx-auto mt-3 max-w-sm">' + deslizador('tam-texto', 'Tamaño', Math.round(textoSel.tam * 1000), 30, 250) + '</div>' : '') +
          '<p class="mt-2 text-center text-[11px] font-bold text-tinta-suave">' + (textoSel ? 'Arrastra el texto para moverlo.' : 'Toca un texto para editarlo o moverlo.') + '</p>';
      } else if (herramienta === 'filtros') {
        html = '<div class="flex gap-2 overflow-x-auto pb-2" style="scrollbar-width:none">' + PRESETS.map(function (p) {
            var activo = filtro.preset === p[0];
            return '<button type="button" data-preset="' + p[0] + '" class="shrink-0 rounded-full border-2 px-3 py-1.5 text-xs font-extrabold ' +
              (activo ? 'border-sol bg-sol text-noche' : 'border-tinta/25') + '">' + p[1] + '</button>';
          }).join('') + '</div>' +
          '<div class="mx-auto mt-2 grid max-w-sm gap-2">' +
            deslizador('brillo', 'Brillo', filtro.brillo, -100, 100) +
            deslizador('contraste', 'Contraste', filtro.contraste, -100, 100) +
            deslizador('saturacion', 'Saturación', filtro.saturacion, -100, 100) +
          '</div>';
      }
      panel.innerHTML = html;
      var caja = panel.querySelector('[data-texto]');
      if (caja && textoSel) caja.value = textoSel.texto;
    }

    function elegirHerramienta(nombre) {
      if (herramienta === 'recortar' && nombre !== 'recortar') {
        // Salir de recortar sin "Aplicar" descarta el recorte pendiente.
        cajaRecorte.classList.add('hidden');
        vistaPlana = null;
        prepararPrevia();
      }
      if (nombre !== 'texto') textoSel = null;
      herramienta = nombre;
      barra.querySelectorAll('[data-herramienta]').forEach(function (b) {
        var activo = b.dataset.herramienta === nombre;
        b.classList.toggle('bg-azul-claro', activo);
        b.classList.toggle('text-azul', activo);
        b.classList.toggle('text-tinta-suave', !activo);
      });
      if (nombre === 'recortar') entrarRecorte();
      mostrarPanel();
      pintar();
    }

    function anadirTexto() {
      var caja = panel.querySelector('[data-texto]');
      var texto = (caja && caja.value || '').trim();
      if (!texto) { if (caja) caja.focus(); return; }
      var nuevo = { tipo: 'texto', texto: texto, color: color, tam: 0.09, x: 0.5, y: 0.5 };
      ops.push(nuevo);
      textoSel = nuevo;
      mostrarPanel();
      pintar();
    }

    panel.addEventListener('click', function (e) {
      var b = e.target.closest('button');
      if (!b) return;
      if (b.dataset.color) {
        color = b.dataset.color;
        if (herramienta === 'texto' && textoSel) textoSel.color = color;
        mostrarPanel();
        pintar();
      } else if (b.hasAttribute('data-girar')) {
        giro = (giro + 90) % 360;
        mostrarVistaRecorte(true);
      } else if (b.dataset.proporcion !== undefined) {
        proporcion = parseFloat(b.dataset.proporcion);
        var vista = canvas._vista;
        recorte = recorteInicial(vista.width, vista.height);
        mostrarPanel();
        pintar();
      } else if (b.hasAttribute('data-aplicar-recorte')) {
        aplicarRecorte();
        elegirHerramienta(modo === 'sticker' ? 'borrador' : 'dibujar');
      } else if (b.hasAttribute('data-anadir-texto')) {
        anadirTexto();
      } else if (b.hasAttribute('data-borrar-texto')) {
        ops = ops.filter(function (o) { return o !== textoSel; });
        textoSel = null;
        mostrarPanel();
        pintar();
      } else if (b.dataset.preset) {
        filtro.preset = b.dataset.preset;
        mostrarPanel();
        refiltrar();
      }
    });
    panel.addEventListener('input', function (e) {
      var t = e.target;
      if (t.dataset.texto !== undefined && textoSel) { textoSel.texto = t.value; pintar(); return; }
      var v = parseFloat(t.value);
      switch (t.dataset.rango) {
        case 'grosor': grosor = v / 1000; break;
        case 'grosor-borrador': grosorBorrador = v / 1000; break;
        case 'tam-texto': if (textoSel) { textoSel.tam = v / 1000; pintar(); } break;
        case 'brillo': case 'contraste': case 'saturacion':
          filtro[t.dataset.rango] = v;
          refiltrar();
          break;
      }
    });
    panel.addEventListener('keydown', function (e) {
      if (e.key === 'Enter' && e.target.dataset.texto !== undefined) {
        e.preventDefault();
        if (textoSel) { textoSel = null; mostrarPanel(); pintar(); } else anadirTexto();
      }
    });
    barra.addEventListener('click', function (e) {
      var b = e.target.closest('[data-herramienta]');
      if (b) elegirHerramienta(b.dataset.herramienta);
    });

    // ------------------------------------------------------------ terminar

    function cerrar(resultado) {
      window.removeEventListener('resize', alRedimensionar);
      document.removeEventListener('keydown', alTeclear);
      if (!dentroDe) document.documentElement.style.overflow = overflowAnterior;
      raiz.remove();
      resolver(resultado);
    }

    async function exportar() {
      if (herramienta === 'recortar') aplicarRecorte();
      var plana = imagenPlana(base.width, base.height);
      var nombre = (archivo.name || 'foto').replace(/\.[^.]+$/, '');
      if (encuadre && plana.width > encuadre.ancho) {
        // Tamaño final: la foto de perfil a 512 px y la portada a 1600 px de ancho (nunca se agrandan).
        plana = copiar(plana, encuadre.ancho, Math.round(encuadre.ancho / encuadre.proporcion));
      }
      if (modo === 'sticker') {
        var s = lienzo(LADO_STICKER, LADO_STICKER);
        var escala = Math.min(LADO_STICKER / plana.width, LADO_STICKER / plana.height);
        var w = plana.width * escala, h = plana.height * escala;
        s.getContext('2d').drawImage(plana, (LADO_STICKER - w) / 2, (LADO_STICKER - h) / 2, w, h);
        var blob = await new Promise(function (r) { s.toBlob(r, 'image/webp', 0.9); });
        if (!blob) blob = await new Promise(function (r) { s.toBlob(r, 'image/png'); });
        var ext = blob.type === 'image/webp' ? 'webp' : 'png';
        return new File([blob], 'sticker.' + ext, { type: blob.type, lastModified: Date.now() });
      }
      var fondo = lienzo(plana.width, plana.height);  // JPEG no tiene transparencia: fondo blanco
      var g = fondo.getContext('2d');
      g.fillStyle = '#ffffff';
      g.fillRect(0, 0, fondo.width, fondo.height);
      g.drawImage(plana, 0, 0);
      var jpg = await new Promise(function (r) { fondo.toBlob(r, 'image/jpeg', 0.88); });
      return new File([jpg], nombre + '.jpg', { type: 'image/jpeg', lastModified: Date.now() });
    }

    raiz.querySelector('[data-editor-accion="cancelar"]').addEventListener('click', function () { cerrar(null); });
    btnDeshacer.addEventListener('click', function () {
      if (!ops.length) return;
      var quitada = ops.pop();
      if (quitada === textoSel) { textoSel = null; mostrarPanel(); }
      pintar();
    });
    raiz.querySelector('[data-editor-accion="listo"]').addEventListener('click', async function () {
      this.disabled = true;
      try { cerrar(await exportar()); }
      catch (e) { this.disabled = false; if (window.mostrarToast) mostrarToast('No se pudo guardar la imagen.', 'error'); }
    });

    function alRedimensionar() {
      if (herramienta === 'recortar' && vistaPlana) mostrarVistaRecorte(false);
      else { prepararPrevia(); pintar(); }
    }
    function alTeclear(e) {
      if (e.key === 'Escape') cerrar(null);
      else if ((e.ctrlKey || e.metaKey) && e.key === 'z' && e.target.tagName !== 'INPUT') btnDeshacer.click();
    }
    window.addEventListener('resize', alRedimensionar);
    document.addEventListener('keydown', alTeclear);

    prepararPrevia();
    elegirHerramienta(herramienta);
  }

  window.EditorFotos = { abrir: abrir };
})();
