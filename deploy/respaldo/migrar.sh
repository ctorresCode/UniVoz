#!/bin/sh
# Migración única desde la instalación anterior (Supabase + fotos en R2) al servidor propio.
# La ejecuta deploy/migrar.sh; no hace falta llamarla a mano.
#
# Variables: SUPABASE_DB_URL (URL de la BD vieja), PG* (BD nueva, del servicio "respaldo"),
#            R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY, R2_ACCOUNT_ID, R2_BUCKET_NAME (bucket de fotos viejo)
set -eu

: "${SUPABASE_DB_URL:?Falta SUPABASE_DB_URL}"
# pg_dump necesita el pooler en modo sesión (5432), no el de transacción (6543).
ORIGEN=$(echo "$SUPABASE_DB_URL" | sed 's/:6543\//:5432\//')

echo "== 1/3 Copiando los datos desde Supabase..."
pg_dump "$ORIGEN" --data-only --no-owner --no-privileges --schema=public \
    --exclude-table=public.django_migrations --file=/tmp/datos.sql

echo "== 2/3 Cargándolos en la base de datos nueva..."
# Vaciar lo que creó "migrate" (tipos de contenido, permisos...) y cargar sin comprobar claves
# foráneas fila a fila (el volcado no viene ordenado por dependencias).
psql -v ON_ERROR_STOP=1 -q <<'SQL'
DO $$
DECLARE t record;
BEGIN
    FOR t IN SELECT tablename FROM pg_tables WHERE schemaname = 'public' AND tablename <> 'django_migrations' LOOP
        EXECUTE format('TRUNCATE TABLE public.%I RESTART IDENTITY CASCADE', t.tablename);
    END LOOP;
END $$;
SQL
{ echo "SET session_replication_role = replica;"; cat /tmp/datos.sql; } | psql -v ON_ERROR_STOP=1 -q >/dev/null
rm -f /tmp/datos.sql
psql -q -c "ANALYZE;"
echo "   Usuarios: $(psql -tA -c 'SELECT count(*) FROM usuarios_usuarioforo') · Hilos: $(psql -tA -c 'SELECT count(*) FROM foro_hilo')"

echo "== 3/3 Copiando las fotos desde R2..."
if [ -n "${R2_BUCKET_NAME:-}" ] && [ -n "${R2_ACCESS_KEY_ID:-}" ]; then
    export RCLONE_CONFIG_R2_TYPE=s3 RCLONE_CONFIG_R2_PROVIDER=Cloudflare
    export RCLONE_CONFIG_R2_ACCESS_KEY_ID="$R2_ACCESS_KEY_ID" RCLONE_CONFIG_R2_SECRET_ACCESS_KEY="$R2_SECRET_ACCESS_KEY"
    export RCLONE_CONFIG_R2_ENDPOINT="https://${R2_ACCOUNT_ID}.r2.cloudflarestorage.com"
    for carpeta in avatars banners hilos respuestas chat_imagenes; do
        rclone copy "r2:${R2_BUCKET_NAME}/${carpeta}" "/media/${carpeta}" --transfers 8 -q || true
    done
    chown -R 1000:1000 /media
    echo "   Fotos copiadas: $(find /media -type f | wc -l)"
else
    echo "   (sin R2_BUCKET_NAME: no se copian fotos)"
fi
echo "== Migración terminada."
