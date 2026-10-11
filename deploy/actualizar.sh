#!/usr/bin/env bash
# Publica la última versión de main: descarga el código, reconstruye, aplica migraciones y
# reinicia sin cortar el servicio más de unos segundos. Lo ejecuta GitHub Actions en cada push
# (ver .github/workflows/desplegar.yml), o a mano: /opt/univoz/deploy/actualizar.sh
set -euo pipefail
cd "$(dirname "$0")/.."

echo "== Descargando la última versión..."
git fetch --quiet origin main
git reset --quiet --hard origin/main

echo "== Construyendo..."
docker compose build --pull web respaldo

echo "== Aplicando migraciones de la base de datos..."
docker compose up -d --wait db redis
docker compose run --rm --no-deps web python manage.py migrate --no-input

echo "== Reiniciando servicios..."
docker compose up -d --remove-orphans
docker image prune -f >/dev/null

echo "== Comprobando que la web responde..."
for _ in $(seq 1 30); do
    if docker compose exec -T web python -c "import urllib.request,os,sys; r=urllib.request.Request('http://127.0.0.1:8000/salud/', headers={'Host': os.environ['ALLOWED_HOSTS'].split(',')[0], 'X-Forwarded-Proto': 'https'}); sys.exit(0 if urllib.request.urlopen(r, timeout=5).status == 200 else 1)" 2>/dev/null; then
        echo "== Publicado: $(git log -1 --format='%h %s')"
        exit 0
    fi
    sleep 2
done
echo "ERROR: la web no responde tras actualizar. Revisa: docker compose logs web --tail 100" >&2
exit 1
