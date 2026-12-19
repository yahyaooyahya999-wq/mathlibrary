#!/usr/bin/env bash
# Deploiement EduNex sur une VM Ubuntu Oracle Cloud Always Free.
# Usage:
#   sudo bash setup.sh                 # domaine automatique sslip.io
#   sudo bash setup.sh mon-domaine.com # domaine personnel (DNS A vers cette VM)
set -euo pipefail

REPO=/opt/edunex
DOMAIN_ARG="${1:-}"

echo "=== 1. Installation Docker ==="
apt-get update -y
apt-get install -y docker.io docker-compose-plugin git curl ca-certificates

echo "=== 2. Recuperation du code ==="
if [ ! -d "$REPO/.git" ]; then
  git clone https://github.com/yahyaooyahya999-wq/mathlibrary.git "$REPO"
else
  git -C "$REPO" pull --ff-only || true
fi
cd "$REPO/deploy/oracle"

echo "=== 3. Domaine public ==="
if [ -n "$DOMAIN_ARG" ]; then
  DOMAIN="$DOMAIN_ARG"
else
  PUBLIC_IP="$(curl -s https://api.ipify.org || curl -s https://ifconfig.me)"
  if [ -z "$PUBLIC_IP" ]; then
    echo "Impossible de detecter l'IP publique. Passez le domaine en argument." >&2
    exit 1
  fi
  # sslip.io : <ip-avec-tirets>.sslip.io pointe toujours vers cette IP.
  DOMAIN="${PUBLIC_IP//./-}.sslip.io"
fi
echo "Domaine : $DOMAIN"

echo "=== 4. Generation des secrets ==="
SECRET_KEY="$(openssl rand -hex 32)"
SYNC_TOKEN="$(openssl rand -base64 48 | tr -d '/+=\n')"
POSTGRES_PASSWORD="$(openssl rand -base64 32 | tr -d '/+=\n')"
ADMIN_PASSWORD="$(openssl rand -base64 18 | tr -d '/+=')"
ADMIN_HASH="$(ADMIN_PASSWORD="$ADMIN_PASSWORD" python3 - <<'PY'
import hashlib, os, secrets
pw = os.environ["ADMIN_PASSWORD"]
salt = secrets.token_urlsafe(12)
digest = hashlib.scrypt(pw.encode(), salt=salt.encode(), n=32768, r=8, p=1,
                        dklen=64, maxmem=132120576).hex()
print(f"scrypt:32768:8:1${salt}${digest}")
PY
)"
# Docker Compose interprete les "$" du fichier .env : on les double.
ADMIN_HASH_COMPOSE="${ADMIN_HASH//\$/\$\$}"

cat > .env <<EOF
ENV=production
DOMAIN=$DOMAIN
PUBLIC_URL=https://$DOMAIN
ACME_EMAIL=admin@$DOMAIN
SECRET_KEY=$SECRET_KEY
ADMIN_PASSWORD_HASH=$ADMIN_HASH_COMPOSE
SYNC_TOKEN=$SYNC_TOKEN
POSTGRES_PASSWORD=$POSTGRES_PASSWORD
STORAGE_BACKEND=local
STORAGE_DIR=/data/pdfs
BEHIND_PROXY=1
TRUSTED_HOSTS=$DOMAIN
MAX_UPLOAD_MB=60
SESSION_HOURS=12
LOG_RETENTION=5000
EOF
chmod 600 .env

echo "=== 5. Demarrage ==="
docker compose up -d --build

echo
echo "============================================================"
echo "Termine. Site public : https://$DOMAIN"
echo "Mot de passe admin   : $ADMIN_PASSWORD"
echo "Jeton de synchronisation (a copier dans sync/sync_config.json) :"
echo "$SYNC_TOKEN"
echo "============================================================"
echo "Ouvrez les ports 80 et 443 dans : Oracle Cloud > VCN > Security Lists > Ingress Rules"
echo "Verifiez : curl -I https://$DOMAIN/api/health"
