# UniVoz en servidor propio (100 % gratis)

Todo corre en un servidor **Oracle Cloud Always Free** (2 núcleos ARM, 12 GB RAM, 200 GB disco,
10 TB de tráfico al mes) con Docker:

| Servicio | Qué hace |
|---|---|
| `web` | Django + gunicorn |
| `db` | PostgreSQL 17 (ajustado a 12 GB) |
| `redis` | Caché, límites anti-spam y eventos en vivo (`/vivo/`) |
| `caddy` | HTTPS automático (Let's Encrypt), compresión y fotos desde el disco |
| `respaldo` | Copia cada 6 h (03, 09, 15 y 21 h de RD) de la base de datos y fotos a un bucket **privado** de R2 |

Cada `git push` a `main` pasa los tests en GitHub y, si van bien, publica solo
(`.github/workflows/desplegar.yml` → `deploy/actualizar.sh`, que también aplica las migraciones).

---

## Instalación (una sola vez)

### 1. Servidor en Oracle Cloud
1. Menú ☰ → **Compute → Instances → Create instance**.
2. **Image:** Canonical **Ubuntu 24.04** · **Shape:** *Ampere* → **VM.Standard.A1.Flex**, **2 OCPU, 12 GB**.
3. **Networking:** deja la VCN nueva y marca **Assign a public IPv4 address**.
4. **SSH keys:** *Generate a key pair* → **descarga la clave privada** (la necesitarás en el paso 5).
5. **Boot volume:** marca *Specify a custom size* → **200 GB**.
6. Crear. Si sale *Out of capacity*, prueba otro *Availability domain* o inténtalo más tarde.
7. Abrir puertos en Oracle: en la instancia → **Subnet → Security List → Add Ingress Rules**:
   origen `0.0.0.0/0`, TCP, puertos `80,443` (y otra regla UDP `443`).

### 2. Dominio gratis
En **duckdns.org** (entra con GitHub o Google) crea un subdominio (ej. `univoz`) y pon la IP pública
del servidor. Quedará `univoz.duckdns.org`. Un dominio propio se puede poner después cambiando
`DOMINIO` en `.env`.

### 3. Bucket privado para copias de seguridad (Cloudflare R2)
R2 → **Create bucket** → nombre `univoz-respaldos`, **sin acceso público**.
Usa las mismas credenciales R2 de antes (o crea un token *Object Read & Write* para ese bucket).

### 4. Instalar
Entra al servidor (`ssh -i clave-descargada.key ubuntu@IP`) y ejecuta:
```bash
curl -fsSL https://raw.githubusercontent.com/<usuario>/<repo>/main/deploy/instalar.sh -o instalar.sh
bash instalar.sh
```
El script pide añadir una *Deploy key* en GitHub (solo lectura) y el dominio. Después completa
`/opt/univoz/.env` (correo, Sentry, R2) con `nano /opt/univoz/.env` y reinicia: `docker compose up -d`.

### 5. Publicación automática
GitHub → repositorio → **Settings → Secrets and variables → Actions → New repository secret**:
- `SERVIDOR_IP` → IP pública del servidor
- `SERVIDOR_CLAVE_SSH` → contenido completo del archivo `.key` descargado en el paso 1

### 6. Traer los datos de Vercel/Supabase (migración única)
En `.env` rellena `SUPABASE_DB_URL` y `R2_BUCKET_NAME` (bucket viejo de fotos) y ejecuta:
```bash
cd /opt/univoz && ./deploy/migrar.sh
```
Copia usuarios, hilos, mensajes… y todas las fotos. Se puede repetir (reemplaza lo anterior).

### 7. Cambio definitivo
Cuando todo esté bien, se añade `vercel.json` con una redirección permanente de
`uni-voz.vercel.app` al dominio nuevo (los enlaces viejos siguen funcionando) y se repite la
migración del paso 6 justo antes, para no perder lo último que se publicó en Vercel.

---

## Día a día (en `/opt/univoz`)

| Tarea | Comando |
|---|---|
| Ver estado | `docker compose ps` |
| Ver errores de la web | `docker compose logs web --tail 100` |
| Publicar a mano | `./deploy/actualizar.sh` |
| Copia de seguridad ahora | `docker compose exec respaldo respaldo.sh ahora` |
| Ver copias guardadas | `docker compose exec respaldo respaldo.sh listar` |
| Crear administrador | `docker compose exec web python manage.py createsuperuser` |
| Consola de Django | `docker compose exec web python manage.py shell` |

### Restaurar una copia
```bash
docker compose exec respaldo respaldo.sh listar                               # elige el archivo
docker compose exec respaldo respaldo.sh restaurar univoz-AAAAMMDD-HHMM.dump  # reemplaza la BD
docker compose restart web
```
Las fotos están en el mismo bucket, carpeta `media/`.

### Vigilancia gratis
- **Errores:** Sentry (`SENTRY_DSN` en `.env`).
- **Caídas:** UptimeRobot (gratis) apuntando a `https://TU-DOMINIO/salud/` cada 5 min: avisa por correo.

### Sobre Oracle Always Free
- Oracle puede reclamar servidores *inactivos* (CPU, red **y** memoria < 20 % durante 7 días).
  PostgreSQL reserva 3 GB (25 % de la RAM) para evitarlo; con tráfico real no es un problema.
- Pasar la cuenta a **Pay As You Go** (sigue costando 0 si no se usan recursos de pago) evita
  la reclamación por inactividad y suele dar acceso a más capacidad. Si lo haces, crea una
  alerta de presupuesto de 1 USD en *Billing → Budgets*.
