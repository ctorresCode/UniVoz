// Carruseles horizontales ([data-carrusel]): flechas, barra arrastrable, rueda del ratón y arrastrar.
// Se usa en el filtro de universidades del tablón y en los filtros del panel de notificaciones.
document.querySelectorAll('[data-carrusel]').forEach(function (carrusel) {
    const pista = carrusel.querySelector('[data-carrusel-pista]');
    const izq = carrusel.querySelector('[data-carrusel-izq]');
    const der = carrusel.querySelector('[data-carrusel-der]');

    const riel = carrusel.querySelector('[data-carrusel-riel]');
    const pulgar = carrusel.querySelector('[data-carrusel-pulgar]');

    function actualizarFlechas() {
        const max = pista.scrollWidth - pista.clientWidth;
        const hayScroll = max > 2;
        izq.disabled = !hayScroll || pista.scrollLeft <= 2;
        der.disabled = !hayScroll || pista.scrollLeft >= max - 2;
        izq.classList.toggle('md:invisible', !hayScroll);
        der.classList.toggle('md:invisible', !hayScroll);
        // Riel: tamaño del pulgar = parte visible; posición = cuánto se ha desplazado
        riel.classList.toggle('hidden', !hayScroll);
        if (hayScroll) {
            const ancho = Math.max(28, riel.clientWidth * pista.clientWidth / pista.scrollWidth);
            pulgar.style.width = ancho + 'px';
            pulgar.style.transform = 'translateX(' + ((riel.clientWidth - ancho) * pista.scrollLeft / max) + 'px)';
        }
    }

    // Arrastrar el pulgar o hacer clic en el riel
    function moverDesdeRiel(clientX, desplazamiento) {
        const r = riel.getBoundingClientRect();
        const ancho = pulgar.offsetWidth;
        const fraccion = Math.min(1, Math.max(0, (clientX - r.left - desplazamiento) / (r.width - ancho)));
        pista.scrollLeft = fraccion * (pista.scrollWidth - pista.clientWidth);
    }
    let agarre = null;
    pulgar.addEventListener('pointerdown', function (e) {
        e.preventDefault(); e.stopPropagation();
        agarre = e.clientX - pulgar.getBoundingClientRect().left;
        pulgar.setPointerCapture(e.pointerId);
    });
    pulgar.addEventListener('pointermove', function (e) { if (agarre !== null) moverDesdeRiel(e.clientX, agarre); });
    pulgar.addEventListener('pointerup', function () { agarre = null; });
    riel.addEventListener('pointerdown', function (e) {
        if (e.target === pulgar) return;
        moverDesdeRiel(e.clientX, pulgar.offsetWidth / 2);
    });

    const paso = function () { return Math.max(200, pista.clientWidth * 0.7); };
    izq.addEventListener('click', function () { pista.scrollBy({ left: -paso(), behavior: 'smooth' }); });
    der.addEventListener('click', function () { pista.scrollBy({ left: paso(), behavior: 'smooth' }); });
    pista.addEventListener('scroll', actualizarFlechas, { passive: true });
    window.addEventListener('resize', actualizarFlechas);

    // Rueda vertical del ratón -> desplazamiento horizontal (sin bloquear el scroll de la página en los extremos)
    pista.addEventListener('wheel', function (e) {
        if (Math.abs(e.deltaY) <= Math.abs(e.deltaX)) return;
        const max = pista.scrollWidth - pista.clientWidth;
        const yendo = e.deltaY > 0 ? pista.scrollLeft < max - 1 : pista.scrollLeft > 1;
        if (!yendo) return;
        e.preventDefault();
        pista.scrollLeft += e.deltaY;
    }, { passive: false });

    // Arrastrar con el ratón (en táctil ya funciona de forma nativa)
    let inicioX = 0, inicioScroll = 0, arrastrando = false, movido = false;
    pista.addEventListener('pointerdown', function (e) {
        if (e.pointerType !== 'mouse' || e.button !== 0) return;
        arrastrando = true; movido = false;
        inicioX = e.clientX; inicioScroll = pista.scrollLeft;
    });
    window.addEventListener('pointermove', function (e) {
        if (!arrastrando) return;
        const dx = e.clientX - inicioX;
        if (Math.abs(dx) > 5) movido = true;
        if (movido) pista.scrollLeft = inicioScroll - dx;
    });
    window.addEventListener('pointerup', function () { arrastrando = false; });
    // Si se arrastró, el clic al soltar no debe abrir la universidad
    pista.addEventListener('click', function (e) { if (movido) { e.preventDefault(); e.stopPropagation(); movido = false; } }, true);
    pista.addEventListener('dragstart', function (e) { e.preventDefault(); });

    // Centrar la universidad seleccionada
    const activa = pista.querySelector('.uv-pastilla.activo');
    if (activa && activa !== pista.firstElementChild) {
        pista.scrollLeft = activa.offsetLeft - pista.offsetLeft - (pista.clientWidth - activa.offsetWidth) / 2;
    }
    actualizarFlechas();
    if (document.fonts) document.fonts.ready.then(actualizarFlechas);
});

// Buscador de universidades del tablón ([data-buscar-uni]): al escribir quedan solo las pastillas que
// coinciden (sigla o nombre completo, sin tildes: data-buscar de cada una, ver usuarios/universidades.py);
// Enter o “Buscar” entra en la primera. Sin JavaScript, el formulario lo resuelve el servidor.
document.querySelectorAll('[data-buscar-uni]').forEach(function (form) {
    const campo = form.querySelector('[data-buscar-uni-campo]');
    const nada = document.querySelector('[data-buscar-uni-nada]');
    // El carrusel de universidades (el panel de notificaciones tiene otro): el que tiene pastillas con data-buscar
    const conNombre = document.querySelector('[data-carrusel-pista] [data-buscar]');
    const pista = conNombre && conNombre.closest('[data-carrusel-pista]');
    if (!campo || !pista) return;
    const normalizar = function (t) {
        return t.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().replace(/\s+/g, ' ').trim();
    };
    const pastillas = function () { return Array.from(pista.querySelectorAll('[data-buscar]')); };
    function coinciden() {
        const q = normalizar(campo.value);
        if (!q) return pastillas();
        const lista = pastillas();
        // La sigla exacta o que empieza así va primero (escribir “u” no debe llevar a “ISFODOSU”)
        const sigla = function (p) { return p.dataset.buscar.split(' ')[0]; };
        return lista.filter(function (p) { return sigla(p) === q; })
            .concat(lista.filter(function (p) { return sigla(p) !== q && sigla(p).startsWith(q); }))
            .concat(lista.filter(function (p) { return !sigla(p).startsWith(q) && p.dataset.buscar.includes(q); }));
    }
    function filtrar() {
        const q = normalizar(campo.value);
        const visibles = new Set(coinciden());
        pastillas().forEach(function (p) { p.classList.toggle('hidden', !!q && !visibles.has(p)); });
        const todo = pista.querySelector('.uv-pastilla:not([data-buscar])');  // “Todo el campus”
        if (todo) todo.classList.toggle('hidden', !!q);
        if (nada) nada.classList.toggle('hidden', !q || visibles.size > 0);
        pista.scrollLeft = 0;
        window.dispatchEvent(new Event('resize'));  // flechas y barra del carrusel al nuevo ancho
    }
    campo.addEventListener('input', filtrar);
    form.addEventListener('submit', function (e) {
        const primera = coinciden()[0];
        if (!normalizar(campo.value)) { e.preventDefault(); campo.focus(); return; }
        if (primera) { e.preventDefault(); location.href = primera.href; }
        // si no coincide ninguna, se envía igual y el servidor avisa
    });
});
