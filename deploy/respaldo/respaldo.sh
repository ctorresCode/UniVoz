#!/bin/sh
# Copias de seguridad de UniVoz en un bucket PRIVADO de Cloudflare R2 (10 GB gratis).
#
#   respaldo.sh programado   -> cada 6 horas: 03:00, 09:00, 15:00 y 21:00 (hora de RD), sin parar
#   respaldo.sh ahora        -> una copia en este momento
#   respaldo.sh listar       -> copias disponibles
#   respaldo.sh restaurar univoz-AAAAMMDD-HHMM.dump  -> REEMPLAZA la base de datos por esa copia
#
# Variables (en .env): R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY, R2_ACCOUNT_ID, R2_RESPALDO_BUCKET
set -eu

DIAS_A_CONSERVAR="${RESPALDO_DIAS:-14}"
# Horas (de RD) en que se copia. Con 4 al día, como mucho se pierden 6 horas si el servidor fallara.
HORAS="${RESPALDO_HORAS:-3 9 15 21}"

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
        echo "Copias programadas a las ${HORAS} h (hora de RD)."
        while true; do
            ahora=$(date +%s)
            hoy=$(date +%Y-%m-%d)
            objetivo=""
            for h in $HORAS; do
                t=$(date -d "$hoy $(printf '%02d' "$h"):00" +%s 2>/dev/null || date -D '%Y-%m-%d %H:%M' -d "$hoy $(printf '%02d' "$h"):00" +%s)
                [ "$t" -le "$ahora" ] && t=$((t + 86400))
                if [ -z "$objetivo" ] || [ "$t" -lt "$objetivo" ]; then objetivo=$t; fi
            done
            echo "Próxima copia: $(date -d "@$objetivo" '+%F %H:%M' 2>/dev/null || echo "en $(( (objetivo - ahora) / 60 )) min")"
            sleep $((objetivo - ahora))
            copia || echo "ERROR: la copia de seguridad falló" >&2
        done
        ;;
    *)
        echo "Uso: respaldo.sh [ahora|listar|restaurar <archivo>|programado]" >&2
        exit 2
        ;;
esac
