#!/bin/sh
# Copias de seguridad de UniVoz en un bucket PRIVADO de Cloudflare R2 (10 GB gratis).
#
#   respaldo.sh programado   -> cada noche a las 03:00 (hora de RD), sin parar (servicio "respaldo")
#   respaldo.sh ahora        -> una copia en este momento
#   respaldo.sh listar       -> copias disponibles
#   respaldo.sh restaurar univoz-AAAAMMDD-HHMM.dump  -> REEMPLAZA la base de datos por esa copia
#
# Variables (en .env): R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY, R2_ACCOUNT_ID, R2_RESPALDO_BUCKET
set -eu

DIAS_A_CONSERVAR="${RESPALDO_DIAS:-14}"

configurar_rclone() {
    if [ -z "${R2_RESPALDO_BUCKET:-}" ] || [ -z "${R2_ACCESS_KEY_ID:-}" ]; then
        echo "AVISO: faltan R2_RESPALDO_BUCKET / R2_ACCESS_KEY_ID en .env: NO se están haciendo copias." >&2
        return 1
    fi
    export RCLONE_CONFIG_R2_TYPE=s3
    export RCLONE_CONFIG_R2_PROVIDER=Cloudflare
    export RCLONE_CONFIG_R2_ACCESS_KEY_ID="$R2_ACCESS_KEY_ID"
    export RCLONE_CONFIG_R2_SECRET_ACCESS_KEY="$R2_SECRET_ACCESS_KEY"
    export RCLONE_CONFIG_R2_ENDPOINT="https://${R2_ACCOUNT_ID}.r2.cloudflarestorage.com"
    export RCLONE_CONFIG_R2_NO_CHECK_BUCKET=true
    DESTINO="r2:${R2_RESPALDO_BUCKET}"
}

copia() {
    configurar_rclone || return 1
    fecha=$(date -u +%Y%m%d-%H%M)
    archivo="/tmp/univoz-${fecha}.dump"
    echo "[$(date -u +%FT%TZ)] Copiando base de datos..."
    pg_dump --format=custom --compress=9 --no-owner --file="$archivo"
    rclone copyto --s3-no-check-bucket "$archivo" "${DESTINO}/bd/univoz-${fecha}.dump"
    rm -f "$archivo"
    rclone delete --min-age "${DIAS_A_CONSERVAR}d" "${DESTINO}/bd/"

    echo "[$(date -u +%FT%TZ)] Copiando fotos..."
    # sync: también quita de la copia las fotos que se borraron (privacidad)
    rclone sync /media "${DESTINO}/media" --fast-list --transfers 8 -q
    echo "[$(date -u +%FT%TZ)] Copia terminada: bd/univoz-${fecha}.dump"
}

case "${1:-ahora}" in
    ahora)
        copia
        ;;
    listar)
        configurar_rclone && rclone lsl "${DESTINO}/bd/"
        ;;
    restaurar)
        archivo="${2:?Indica el archivo (respaldo.sh listar)}"
        configurar_rclone
        rclone copyto "${DESTINO}/bd/${archivo}" /tmp/restaurar.dump
        pg_restore --clean --if-exists --no-owner --dbname="$PGDATABASE" /tmp/restaurar.dump
        rm -f /tmp/restaurar.dump
        echo "Base de datos restaurada desde ${archivo}. Reinicia la web: docker compose restart web"
        ;;
    programado)
        export TZ=America/Santo_Domingo
        echo "Copias programadas cada día a las 03:00 (hora de RD)."
        while true; do
            ahora=$(date +%s)
            objetivo=$(date -d "$(date +%Y-%m-%d) 03:00" +%s 2>/dev/null || date -D '%Y-%m-%d %H:%M' -d "$(date +%Y-%m-%d) 03:00" +%s)
            [ "$objetivo" -le "$ahora" ] && objetivo=$((objetivo + 86400))
            sleep $((objetivo - ahora))
            copia || echo "ERROR: la copia de seguridad falló" >&2
        done
        ;;
    *)
        echo "Uso: respaldo.sh [ahora|listar|restaurar <archivo>|programado]" >&2
        exit 2
        ;;
esac
