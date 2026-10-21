# Guía de mantenimiento de UniVoz

Apuntes para mantener UniVoz sana, segura y rápida. Escrita el 17 de octubre de 2026 (versión v59 en Heroku).
No contiene contraseñas ni la dirección secreta del panel: esas viven solo en Heroku y en tu gestor de contraseñas.

---

## 1. Cómo está UniVoz hoy

| Área | Estado | Comentario |
|---|---|---|
| Funciones | ✅ Completo | Tablón, hilos con fotos y encuestas, comentarios, likes, chat con fotos, stickers y editor, notificaciones en vivo, buzón de ideas, perfiles, roles, moderación en vivo, borrar cuenta. |
| Seguridad | ✅ Muy bien | 0 vulnerabilidades conocidas en librerías, revisión de Django sin avisos, panel de admin con 404 para todos menos tú, bloqueo tras 8 intentos de login, filtro de imágenes sexuales. |
| Rendimiento | ✅ Muy bien | Respuesta típica 9 ms, memoria al ~40 % (200 de 512 MB), páginas sin saltos ni parpadeos. |
| Fiabilidad | 🟡 Bien | Copias diarias de la base de datos, monitor de caídas, avisos de errores (Sentry). Un solo servidor: si se cae, se cae todo hasta que Heroku lo reinicia. |
| Moderación | ✅ Bien | Reportes, ocultado automático tras 8 reportes de cuentas con al menos 3 días de antigüedad, staff con panel en vivo, historial de quién hizo qué, resumen diario por correo. |
| Pruebas | ✅ Muy bien | 259 pruebas automáticas que se ejecutan antes de cada publicación: si alguna falla, no se publica. |
| Costos | ✅ Cubierto hasta sep-2028 | ~12 USD/mes, pagados con tu crédito de estudiante de Heroku (13 USD/mes hasta septiembre de 2028). Después, ~12 USD/mes a tu tarjeta (ver sección 7). |

**Riesgos principales:**
1. **Dependes de tu crédito de estudiante** en Heroku: vence en **septiembre de 2028** (sección 7).
2. **Solo hay un admin (tú).** Si pierdes el acceso a tu cuenta o a tu correo, nadie puede administrar UniVoz. Ver sección 5.
3. **Las fotos no tienen copia de seguridad.** La base de datos sí. Cloudflare R2 es muy fiable, pero si alguien borra el almacén, las fotos se pierden.
4. **El correo sale por Resend** desde no-reply@univoz.com.do (plan gratis: 100 correos al día y 3.000 al mes). Sobra hoy; con miles de usuarios habrá que pasar a su plan de pago.

---

## 2. Rutina de mantenimiento

### Cada día (2 minutos)
- Abre **Moderación** en UniVoz y atiende los casos pendientes. Los graves (acoso, contenido sexual, exponer a alguien, violencia) te llegan además por correo y notificación al instante.
- Revisa el correo de **soporte.univoz@gmail.com**: resumen de reportes (8:00 a. m.), avisos de UptimeRobot si el sitio se cae, y errores de Sentry.

### Cada semana (10 minutos)
- **Heroku → univoz → Metrics:** memoria por debajo de 70 %, sin errores R14 ni H en rojo.
- **Sentry:** mira si hay errores nuevos que se repiten.
- **Historial de Moderación:** que el staff esté actuando bien (quién ocultó o suspendió qué).

### Cada mes (20 minutos)
- **Descarga una copia de la base de datos a tu PC** (Heroku solo guarda las de los últimos días):
  `heroku pg:backups:download -a univoz` → guarda el archivo en un lugar seguro (no en el repositorio).
- **Limpia fotos huérfanas** (fotos que ya nadie usa):
  `heroku run -a univoz -- python manage.py limpiar_archivos_huerfanos` (solo muestra) y, si todo se ve bien, el mismo comando con `--borrar`.
- **Cloudflare → R2:** mira cuánto espacio ocupan las fotos (gratis hasta 10 GB).
- **Google Search Console:** que UniVoz siga indexada y sin errores.

### Cada 3 meses
- **Actualizar librerías** (pídeselo a Claude): Django y el resto reciben arreglos de seguridad. Se actualiza, se pasan las 259 pruebas y se publica.
- **Revisar el staff:** quita el rol a quien ya no modere.
- **Cambiar la contraseña del admin** si la has usado en algún lugar que no sea tuyo.

### Fechas fijas (apúntalas en tu calendario)
| Fecha | Qué | Qué pasa si se olvida |
|---|---|---|
| **Octubre de 2027** | **Renovar el dominio univoz.com.do en NIC.DO** (se compró en oct-2026, por un año). Activa la renovación automática si existe. | **UniVoz deja de abrir.** Es lo más grave de esta lista. |
| **Septiembre de 2028** | Se acaba el crédito de estudiante: desde octubre de 2028 Heroku cobra ~12 USD/mes a tu tarjeta | Si la tarjeta vence o no tiene fondos, Heroku apaga la app |
| Octubre de 2027 | Python 3.11 deja de recibir arreglos de seguridad: subir a 3.12 o 3.13 (tarea para Claude) | Nada inmediato, pero sin parches |
| Abril de 2028 | Django 5.2 deja de recibir arreglos: subir a la siguiente versión LTS | Igual |

---

## 3. Señales de alerta y qué hacer

| Si ves esto… | Significa | Qué hacer |
|---|---|---|
| Correo de UptimeRobot «UniVoz is DOWN» | El sitio no responde | Ver sección 6 (emergencias) |
| Memoria en Heroku > 70 % de forma constante | Mucha gente o algo consumiendo memoria | Pide a Claude que lo revise; puede tocar subir de plan |
| Errores **R14** en Heroku | El servidor se quedó sin memoria | Urgente: revisar o subir a un dyno más grande |
| Tiempos de respuesta > 500 ms de forma constante | El servidor no da abasto | Momento de crecer (sección 7) |
| Base de datos > 800 MB (de 1 GB) | Se va a llenar | Subir el plan de Postgres (essential-1) |
| Fotos en R2 > 8 GB (de 10 GB gratis) | Se acaba el espacio gratis | Limpiar huérfanas o asumir el costo (centavos por GB) |
| Gente dice que no le llega el código por correo | Límite diario de Resend (100/día gratis) o el correo cayó en spam | Mira en resend.com → Emails si salió y si rebotó; si se llega al límite, su plan de pago |
| Muchos reportes de la misma cuenta | Alguien problemático | Suspender desde Moderación |
| El filtro bloquea fotos normales (o deja pasar malas) | Umbrales del filtro | Ajustar `UMBRAL_BLOQUEO` / `UMBRAL_REVISION` en `foro/filtro_imagenes.py` |

---

## 4. Moderación: cómo llevarla bien

- **Responde rápido a lo grave.** Acoso, fotos íntimas, amenazas: actúa en minutos, no en días. El sistema te avisa al instante.
- **Ante la duda, oculta y revisa.** Ocultar se puede deshacer; el daño a una persona no.
- **El staff solo modera.** No tiene acceso a tu panel, no puede suspender a otros staff ni a ti, y todo lo que hace queda en el Historial.
- **Elige staff de confianza** y pocos. Si alguien abusa, le quitas el rol en un clic (panel → Usuarios → «Quitar staff»).
- **Contenido con menores de edad: nunca lo descargues, reenvíes ni guardes.** Ocúltalo y suspende la cuenta desde Moderación (el reporte conserva la copia), y denúncialo a las autoridades: la Procuraduría Especializada contra Crímenes y Delitos de Alta Tecnología (PEDATEC) o el DICAT de la Policía Nacional. No borres la cuenta: la información puede hacer falta para la investigación.
- **Si la policía o un juez te pide datos**, la Política de Privacidad ya dice que se entregan con orden judicial. Antes de entregar nada, consulta a un abogado.
- **Avisos a toda la comunidad** (mantenimiento, novedades): panel de admin → Avisos globales.

---

## 5. Seguridad de tus cuentas

UniVoz es tan segura como la cuenta más débil que la controla. **Activa la verificación en dos pasos (2FA) en todas:**

| Cuenta | Por qué importa |
|---|---|
| **GitHub** (ctorresCode) | Quien entre puede cambiar el código y publicarlo |
| **Heroku** | Controla el servidor, la base de datos y todas las claves |
| **Cloudflare** | Controla el dominio y todas las fotos |
| **NIC.DO** | Controla el dominio univoz.com.do |
| **Gmail de soporte** (soporte.univoz@gmail.com) | Recibe avisos y es la vía para recuperar otras cuentas |
| **Tu cuenta Cube en UniVoz** | Es la única cuenta admin |

Además:
- **Usa un gestor de contraseñas** (Bitwarden es gratis) y guarda ahí la dirección secreta del panel de admin.
- **Nunca compartas la dirección del panel** ni la contraseña de Cube. El staff no la necesita.
- **Si se filtra una clave** (de R2, de correo, la SECRET_KEY…): cámbiala en el servicio y en Heroku → Settings → Config Vars. Claude puede ayudarte.
- **Borra del Escritorio `ElevenLabsClave.txt`** si todavía existe: es una clave en texto plano.
- Plan de respaldo para el acceso de admin: si algún día pierdes la cuenta Cube, se puede crear otro admin con `heroku run -a univoz -- python manage.py createsuperuser` (solo quien controla Heroku puede hacerlo).

---

## 6. Emergencias

### El sitio no abre
1. Mira **status.heroku.com** y **cloudflarestatus.com**: si ellos están caídos, solo queda esperar.
2. **Heroku → univoz → Activity:** ¿hubo una publicación justo antes? Entonces vuelve a la versión anterior:
   `heroku releases -a univoz` y luego `heroku releases:rollback vXX -a univoz` (la última que funcionaba).
3. **Reinicia el servidor:** `heroku ps:restart -a univoz`.
   - Si el problema empezó con el servidor asíncrono (websockets, oct-2026), se puede volver al servidor clásico
     sin publicar nada: `heroku config:set GUNICORN_APP=config.wsgi GUNICORN_WORKER_CLASS=gthread -a univoz`
     (para regresar: `heroku config:unset GUNICORN_APP GUNICORN_WORKER_CLASS -a univoz`). Los websockets dejan de
     funcionar, pero el tiempo real sigue por la vía de siempre.
4. Mira los registros: `heroku logs -a univoz --tail` y pásale a Claude lo que salga.

### Se borraron datos por error
- Heroku guarda copias diarias (4:00 a. m.): `heroku pg:backups -a univoz` las lista.
- **Restaurar sobreescribe la base de datos actual** (se pierde lo de después de la copia). Hazlo solo con ayuda de Claude.

### Alguien entró a una cuenta que no es suya
- Suspéndela desde el panel (Usuarios → «Suspender»), cambia la contraseña y revisa qué hizo.

### Un ataque de spam o de cuentas falsas
- Los límites anti-spam ya frenan lo básico. Si es masivo: Cloudflare → activa el modo «Under Attack» (requiere poner el dominio en modo proxy, pídeselo a Claude).

---

## 7. Costos y cuándo crecer

**Hoy (~15 USD/mes, con el crédito de estudiante):**
- Servidor web Basic: ~7 USD
- Base de datos Postgres essential-0: ~5 USD
- Redis (Heroku Key-Value Store Mini, desde el 18-oct-2026): ~3 USD — caché, sesiones, límites anti-spam,
  tiempo real y websockets
- Gratis: Heroku Scheduler, Cloudflare (DNS, fotos hasta 10 GB), Sentry, UptimeRobot, Gmail, Resend (correos)

**El crédito (visto el 17-oct-2026 en Heroku → Account settings → Billing):** 312 USD en total = 13 USD al mes
durante 24 meses, de octubre de 2026 a septiembre de 2028. Lo que no se usa en un mes se pierde.
- Mientras UniVoz cueste menos de 13 USD al mes, pagas 0.
- Si un mes pasa de 13 USD (por ejemplo, al añadir Redis), Heroku cobra **solo la diferencia** a la tarjeta registrada.
- Con Redis el total (~15 USD) pasa del crédito: Heroku cobra ~2 USD al mes a la tarjeta.
- Desde octubre de 2028 se cobra todo (~15 USD/mes con la configuración actual).

**Cuándo crecer** (con varios cientos de personas conectadas a la vez, o si aparecen las señales de la sección 3):

| Paso | Costo aprox. | Qué da |
|---|---|---|
| Segundo servidor web | +7 USD/mes | El doble de capacidad y no se cae todo si falla uno |
| Postgres essential-1 | +4 USD/mes | 10 GB de base de datos |
| Resend de pago | 20 USD/mes | 50.000 correos al mes, sin límite diario |

Crecer es un cambio de configuración, no reescribir UniVoz: el código ya está preparado.

---

## 8. Cómo hacer cambios sin romper nada

1. Los cambios se hacen en tu PC y se prueban: `python manage.py test` (deben pasar todas).
2. Si se tocan estilos: `node_modules/.bin/tailwindcss -i static/css/input.css -o static/css/output.css --minify`.
3. Se suben a GitHub (`git push`). GitHub Actions vuelve a pasar las pruebas y, solo si pasan, publica en Heroku.
4. Si algo sale mal en producción: `heroku releases:rollback` (sección 6).
5. **Nunca subas al repositorio** archivos `.env`, copias de la base de datos ni claves.

---

## 9. Dónde está cada cosa

| Qué | Dónde |
|---|---|
| Código | GitHub: ctorresCode/UniVoz (privado) |
| Servidor y base de datos | Heroku, app `univoz` |
| Dominio | NIC.DO (registro) + Cloudflare (DNS) |
| Fotos públicas | Cloudflare R2, almacén `univoz-media`, servido en fotos.univoz.com.do |
| Fotos del chat y stickers | Cloudflare R2, almacén privado (enlaces firmados) |
| Correo de avisos | soporte.univoz@gmail.com (envía por Gmail) |
| Errores | Sentry |
| Caídas | UptimeRobot (cuenta UniVoz) → /salud/ cada 5 min |
| Tareas programadas | Heroku Scheduler: resumen de reportes, 12:00 UTC (8:00 a. m. RD) |
| Copias de la base de datos | Heroku, diarias a las 4:00 a. m. RD |
| Panel de admin | Dirección secreta en Heroku → Config Vars → `ADMIN_URL` (solo abre con la cuenta Cube) |
| Moderación para el staff | univoz.com.do/moderacion/ |

---

## 10. Ideas para el futuro (no urgentes)

- **App en Google Play:** empaquetar la web como app (el botón de borrar cuenta, que es obligatorio, ya está).
- **Copia de seguridad de las fotos** a un segundo almacén.
- **Estadísticas de uso** respetuosas con la privacidad (cuánta gente entra, qué usa), sin anuncios ni rastreo.
- **Verificación en dos pasos** para las cuentas de admin y staff dentro de UniVoz.
- **Normas de la comunidad** visibles (qué se permite y qué no), enlazadas desde el registro.
