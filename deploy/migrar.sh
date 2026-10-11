#!/usr/bin/env bash
# Migración ÚNICA desde Vercel + Supabase + R2 a este servidor: copia todos los datos y fotos.
# Requiere en .env: SUPABASE_DB_URL y (para las fotos) R2_BUCKET_NAME + credenciales R2.
# Borra lo que haya en la base de datos nueva antes de copiar, así que puede repetirse.
set -euo pipefail
cd "$(dirname "$0")/.."

read -r -p "Esto reemplaza TODOS los datos del servidor por los de Supabase. ¿Seguir? (escribe si) " respuesta
[ "$respuesta" = "si" ] || { echo "Cancelado."; exit 1; }

docker compose up -d --wait db redis
docker compose build respaldo
docker compose run --rm --no-deps web python manage.py migrate --no-input
docker compose run --rm respaldo migrar.sh
echo
echo "Listo. Revisa la web y, si todo está bien, sigue con el paso de la redirección en deploy/README.md."
