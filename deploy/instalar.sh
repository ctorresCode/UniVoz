#!/usr/bin/env bash
# Instalación inicial de UniVoz en un servidor Ubuntu nuevo (Oracle Cloud Always Free, ARM).
# Se ejecuta UNA vez, como el usuario "ubuntu":
#
#   curl -fsSL https://raw.githubusercontent.com/<usuario>/<repo>/main/deploy/instalar.sh -o instalar.sh
#   bash instalar.sh
#
# Hace: actualizaciones automáticas de seguridad, swap, firewall (80/443), Docker, clave de
# despliegue para GitHub, descarga del código en /opt/univoz, .env con secretos generados y arranque.
set -euo pipefail

DIR=/opt/univoz
log() { printf '\n\033[1;33m== %s\033[0m\n' "$*"; }

[ "$(id -u)" -ne 0 ] || { echo "Ejecútalo como el usuario normal (ubuntu), no como root."; exit 1; }

log "1/7 Actualizando el sistema y activando parches de seguridad automáticos"
sudo apt-get update -qq
sudo DEBIAN_FRONTEND=noninteractive apt-get upgrade -y -qq
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq git unattended-upgrades iptables-persistent ca-certificates curl
sudo dpkg-reconfigure -f noninteractive unattended-upgrades

log "2/7 Memoria de intercambio (swap) de 2 GB"
if ! swapon --show | grep -q /swapfile; then
    sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile
    sudo mkswap /swapfile >/dev/null && sudo swapon /swapfile
    echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab >/dev/null
fi

log "3/7 Abriendo los puertos web (80 y 443) en el firewall del servidor"
# Las imágenes de Ubuntu de Oracle traen iptables que bloquea todo salvo SSH.
for regla in "-p tcp --dport 80" "-p tcp --dport 443" "-p udp --dport 443"; do
    # Las reglas deben ir ANTES del REJECT final de Oracle.
    # shellcheck disable=SC2086
    if ! sudo iptables -C INPUT $regla -j ACCEPT 2>/dev/null; then
        pos=$(sudo iptables -L INPUT --line-numbers -n | awk '/REJECT/ {print $1; exit}')
        # shellcheck disable=SC2086
        if [ -n "$pos" ]; then sudo iptables -I INPUT "$pos" $regla -j ACCEPT; else sudo iptables -A INPUT $regla -j ACCEPT; fi
    fi
done
sudo netfilter-persistent save >/dev/null

log "4/7 Instalando Docker"
if ! command -v docker >/dev/null; then
    curl -fsSL https://get.docker.com | sudo sh
    sudo usermod -aG docker "$USER"
fi
sudo systemctl enable --now docker >/dev/null

log "5/7 Clave para descargar el código desde GitHub"
CLAVE=~/.ssh/univoz_github
if [ ! -f "$CLAVE" ]; then
    ssh-keygen -t ed25519 -N "" -C "servidor-univoz" -f "$CLAVE" >/dev/null
    cat >> ~/.ssh/config <<EOF
Host github.com
    IdentityFile $CLAVE
    IdentitiesOnly yes
EOF
    ssh-keyscan -t ed25519 github.com >> ~/.ssh/known_hosts 2>/dev/null
fi
echo
echo "Copia esta clave y añádela en GitHub: tu repositorio > Settings > Deploy keys > Add deploy key"
echo "(título: servidor-univoz, SIN marcar 'Allow write access'):"
echo
cat "$CLAVE.pub"
echo
read -r -p "Cuando la hayas añadido, escribe la dirección SSH del repositorio (ej. git@github.com:usuario/repo.git): " REPO

log "6/7 Descargando el código en $DIR"
sudo mkdir -p "$DIR" && sudo chown "$USER" "$DIR"
if [ ! -d "$DIR/.git" ]; then
    git clone --quiet "$REPO" "$DIR"
fi
cd "$DIR"

if [ ! -f .env ]; then
    read -r -p "Dominio del sitio (ej. univoz.duckdns.org): " DOMINIO
    cp deploy/env.servidor.ejemplo .env
    secreto() { head -c 48 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c "$1"; }
    sed -i "s|^DOMINIO=.*|DOMINIO=$DOMINIO|; s|^SECRET_KEY=.*|SECRET_KEY=$(secreto 60)|; s|^POSTGRES_PASSWORD=.*|POSTGRES_PASSWORD=$(secreto 40)|" .env
    chmod 600 .env
    echo
    echo "Se creó $DIR/.env con claves aleatorias. Completa el correo, Sentry y R2 con: nano $DIR/.env"
fi

log "7/7 Arrancando UniVoz (la primera vez tarda unos minutos)"
sudo docker compose build
sudo docker compose up -d --wait db redis
sudo docker compose run --rm --no-deps web python manage.py migrate --no-input
sudo docker compose up -d

echo
echo "✔ UniVoz está en marcha. Próximos pasos (deploy/README.md):"
echo "   - Si vienes de Vercel/Supabase: completa .env y ejecuta  ./deploy/migrar.sh"
echo "   - Crea tu cuenta de administrador:  sudo docker compose exec web python manage.py createsuperuser"
echo "   - Cierra sesión y vuelve a entrar para usar 'docker' sin sudo."
