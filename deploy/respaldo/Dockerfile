# Copias de seguridad (pg_dump 17 + rclone hacia Cloudflare R2) y migración desde Supabase.
FROM postgres:17-alpine
RUN apk add --no-cache rclone tzdata
COPY respaldo.sh migrar.sh /usr/local/bin/
RUN chmod +x /usr/local/bin/respaldo.sh /usr/local/bin/migrar.sh
ENTRYPOINT []
CMD ["respaldo.sh", "programado"]
