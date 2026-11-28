/* Visitante sin cuenta que abrió un enlace compartido (un hilo o un carnet): puede leer, abrir las fotos,
   ver más comentarios e ir a otros hilos y carnets. Todo lo demás (like, comentar, votar, seguir,
   reportar, enviar...) abre la ventana “Únete a UniVoz” (foro/partials/barra_publica.html). */
(function () {
  'use strict';
  const dialogo = document.getElementById('dialogo-unete');
  const contenido = document.getElementById('contenido-app');
  if (!dialogo || !contenido) return;

  // Lo que sí se puede hacer sin cuenta
  const LIBRE = '[data-visor], [onclick*="VisorGlobal"], [hx-get], [data-url^="/detalle/"], [data-publico]';
  // Lo que pide cuenta
  const PIDE_CUENTA = 'button, [hx-post], [data-url], [role="button"], form, input, textarea, select, label';

  // En captura: llega antes que htmx y que los onclick de las tarjetas
  document.addEventListener('click', function (e) {
    if (!contenido.contains(e.target)) return;
    const enlace = e.target.closest('a[href]');
    if (enlace && !enlace.matches('[hx-post]')) return;  // los enlaces llevan a su página (o a entrar)
    const t = e.target.closest(PIDE_CUENTA);
    if (!t || !contenido.contains(t) || t.closest(LIBRE) === t || (t.matches('[data-url]') && t.closest(LIBRE))) return;
    e.preventDefault();
    e.stopPropagation();
    if (!dialogo.open) dialogo.showModal();
  }, true);
  document.addEventListener('submit', function (e) {
    if (!contenido.contains(e.target)) return;
    e.preventDefault();
    e.stopPropagation();
    if (!dialogo.open) dialogo.showModal();
  }, true);

  dialogo.addEventListener('click', function (e) {
    if (e.target === dialogo || e.target.closest('[data-cerrar-dialogo]')) dialogo.close();
  });
})();
