<div align="center">

<img src="docs/capturas/logo.png" alt="UniVoz" width="120">

# UniVoz

**El tablón de las universidades dominicanas.**
Una red social hecha por estudiantes, para estudiantes: hilos de tu campus y de todo el país, chat, buzón de ideas y mucho más.

[**🌐 Abrir UniVoz**](https://univoz-fbbed3a45d97.herokuapp.com) · [Instalar la app](#-app-instalable-pwa) · [Funciones](#-funciones) · [Instalación local](#-instalación-local)

![Django](https://img.shields.io/badge/Django-5.2-0f1b3d?logo=django&logoColor=white)
![Python](https://img.shields.io/badge/Python-3.11-1f5bff?logo=python&logoColor=white)
![Tailwind](https://img.shields.io/badge/Tailwind-v4-20c88c?logo=tailwindcss&logoColor=white)
![htmx](https://img.shields.io/badge/htmx-2.0-8f7cff)
![PWA](https://img.shields.io/badge/PWA-instalable-ffd23f)
![Tests](https://img.shields.io/badge/tests-142%20pasando-20c88c)

<img src="docs/capturas/tablon.webp" alt="Tablón de UniVoz" width="100%">

</div>

---

## 📸 Capturas

<table>
  <tr>
    <td width="50%"><img src="docs/capturas/tablon-oscuro.webp" alt="Tablón en modo oscuro"><br><sub><b>Modo oscuro</b> · "tablón de noche"</sub></td>
    <td width="50%"><img src="docs/capturas/hilo.webp" alt="Detalle de un hilo"><br><sub><b>Hilo</b> con mosaico de fotos</sub></td>
  </tr>
  <tr>
    <td><img src="docs/capturas/perfil.webp" alt="Perfil (carnet estudiantil)"><br><sub><b>Perfil</b> con estética de carnet estudiantil</sub></td>
    <td><img src="docs/capturas/notificaciones.webp" alt="Panel de notificaciones"><br><sub><b>Notificaciones</b> agrupadas y con filtros</sub></td>
  </tr>
  <tr>
    <td><img src="docs/capturas/buzon-de-ideas.webp" alt="Buzón de ideas"><br><sub><b>Buzón de ideas</b>: la comunidad propone y vota</sub></td>
    <td><img src="docs/capturas/login.webp" alt="Inicio de sesión"><br><sub><b>Acceso</b> con el collage de universidades de RD</sub></td>
  </tr>
</table>

<p align="center">
  <img src="docs/capturas/movil-tablon.webp" alt="Tablón en el móvil" width="22%">
  <img src="docs/capturas/movil-chat-oscuro.webp" alt="Chat en el móvil (modo oscuro)" width="22%">
  <img src="docs/capturas/movil-perfil-oscuro.webp" alt="Perfil en el móvil (modo oscuro)" width="22%">
  <img src="docs/capturas/movil-menu.webp" alt="Menú de la cuenta en el móvil" width="22%">
</p>

---

## ✨ Funciones

### Comunidad
- **Tablón** con hilos de texto y hasta **4 fotos**, filtrable por universidad (18 universidades dominicanas) y con carga infinita.
- **Comentarios y respuestas anidadas**, **me gusta** y botón **compartir**.
- **Perfiles tipo carnet estudiantil**: avatar, portada, biografía, seguidores y galería de fotos.
- **Explorar** para encontrar compañeros.
- **Buzón de ideas**: la comunidad propone mejoras para UniVoz y vota a favor o en contra.

### Comunicación
- **Chat privado** entre personas que se siguen mutuamente, con fotos y respuestas a mensajes.
- **Notificaciones** agrupadas ("ana, bob y 3 más…"), con filtros (respuestas, me gusta, seguidores).
- **Tiempo real**: hilos nuevos, likes, comentarios y mensajes aparecen sin recargar.
- **Notificaciones push** en el celular o el PC, aunque la app esté cerrada.

### Seguridad y moderación
- **Reportar** hilos, comentarios, mensajes y perfiles (con motivo); el contenido se oculta solo al llegar a un umbral de reportes de cuentas con antigüedad.
- **Bloquear** usuarios: dejan de verse, seguirse, escribirse y notificarse.
- **Panel de reportes** en el admin con acciones de resolver, descartar, ocultar o suspender cuentas.
- **Recuperación de cuenta sin correo** mediante un código de recuperación único, o por correo si se añadió uno.
- Protección contra fuerza bruta (**django-axes**), **límites de uso** contra spam (django-ratelimit), cabeceras de seguridad, HTTPS obligatorio y **fotos sin metadatos** (se elimina el GPS).

### Experiencia
- Diseño propio **"tablón del campus"**: papel con puntos, notas adhesivas, stickers por universidad y sombras sólidas.
- **Modo oscuro** con selector Claro / Oscuro / Automático, sin destello al cargar.
- **App instalable (PWA)** con icono propio, pantalla completa y página sin conexión.
- Las fotos se **reducen en el navegador** antes de subirse (5 MB → ~300 KB): subidas casi instantáneas.
- Totalmente **responsive**, pensado primero para el celular.

---

## 📱 App instalable (PWA)

UniVoz se instala como una app, sin tienda:

| Dispositivo | Cómo instalar |
|---|---|
| **Android (Chrome)** | Aparece el aviso **"Instala UniVoz en tu celular"** → *Instalar*. También en el menú de tu cuenta → *Instalar app*. |
| **iPhone (Safari)** | Botón **Compartir** → **"Añadir a pantalla de inicio"**. |
| **PC (Chrome / Edge)** | Icono de instalar en la barra de direcciones, o menú de tu cuenta → *Instalar app*. |

Después, en el menú de tu cuenta → **Activar notificaciones**.

---

## 🛠️ Tecnologías

| Capa | Tecnología |
|---|---|
| Backend | **Django 5.2** · Python 3.11 · gunicorn |
| Frontend | Plantillas de Django · **htmx 2** · **Tailwind CSS v4** · JavaScript sin frameworks |
| Base de datos | **PostgreSQL** (Heroku Postgres) · SQLite en desarrollo |
| Archivos | **Cloudflare R2** (compatible con S3) vía django-storages |
| Estáticos | **WhiteNoise** con Brotli/gzip y caché de un año |
| Tiempo real | Endpoint propio `/vivo/` + `/estado/` (sondeo ligero, sin servicios externos) |
| Push | **Web Push** con claves VAPID (pywebpush) |
| Errores | **Sentry** |
| Hosting | **Heroku** (despliegue automático desde GitHub Actions) |

### Arquitectura

```
          Usuarios (celular / PC / app instalada)
                          │
                          ▼
        ┌───────────────────────────────────┐
        │  Heroku · Django + gunicorn        │  ← web, API de tiempo real y push
        └─────────┬───────────────┬─────────┘
                  │               │
                  ▼               ▼
        ┌─────────────────┐ ┌─────────────────┐
        │ Heroku Postgres │ │ Cloudflare R2   │
        │ (datos)         │ │ (fotos)         │
        └─────────────────┘ └─────────────────┘
```

---

## 🚀 Instalación local

**Requisitos:** Python 3.11+, Node.js 18+ (solo para compilar el CSS) y Git.

```bash
git clone https://github.com/ctorresCode/<repositorio>.git
cd <repositorio>

python -m venv venv
venv\Scripts\activate          # Windows
# source venv/bin/activate     # macOS / Linux

pip install -r requirements.txt
npm install                    # Tailwind

cp .env.example .env           # y rellena SECRET_KEY (el resto es opcional en local)
python manage.py migrate
python manage.py cargar_demo   # universidades, usuarios y hilos de prueba
python manage.py runserver
```

Abre `http://127.0.0.1:8000`. Usuarios de prueba: `demo`, `mariela`, `jose`, `ana` · contraseña `UniVoz-demo-2026`.

### Compilar el CSS
```bash
npx @tailwindcss/cli -i static/css/input.css -o static/css/output.css --watch
```
`output.css` está versionado: compílalo con `--minify` antes de hacer commit.

### Tests
```bash
python manage.py test
```

### Variables de entorno principales

| Variable | Para qué |
|---|---|
| `SECRET_KEY`, `DEBUG`, `ALLOWED_HOSTS` | Básicas de Django |
| `DATABASE_URL` | Base de datos (en local: `sqlite:///db.sqlite3`) |
| `R2_*`, `USE_CLOUD_STORAGE` | Fotos en Cloudflare R2 |
| `EMAIL_*` | Envío de códigos por correo (Gmail SMTP) |
| `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY` | Notificaciones push |
| `SENTRY_DSN` | Aviso de errores en producción |

Ver [`.env.example`](.env.example) para la lista completa.

---

## ☁️ Despliegue

Cada `git push` a `main`:
1. **GitHub Actions** pasa los tests ([`desplegar.yml`](.github/workflows/desplegar.yml)).
2. Si pasan, publica en **Heroku**.
3. Heroku aplica las **migraciones** automáticamente (fase `release` del [`Procfile`](Procfile)).

En [`deploy/`](deploy/) hay además una configuración completa con **Docker** (web, PostgreSQL, Redis, Caddy con HTTPS y copias de seguridad automáticas a R2) para un servidor propio.

---

## 📂 Estructura

```
config/        Ajustes, URLs y utilidades de Django
foro/          Tablón, hilos, comentarios, notificaciones, reportes, tiempo real, push y PWA
usuarios/      Cuentas, perfiles, chat, seguridad, recuperación y bloqueos
templates/     Base de páginas de error, sin conexión y piezas comunes
static/        CSS (Tailwind), JS (htmx, carrusel, moderación, PWA, service worker), fuentes e iconos
deploy/        Docker y scripts para servidor propio
docs/          Capturas de este README
```

---

<div align="center">

Hecho en República Dominicana 🇩🇴 por **Carlos Torres** · [Apoyar UniVoz](https://ko-fi.com/cubedube)

</div>
