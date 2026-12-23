#!/usr/bin/env bash
# أول نشر على الخادم: ينشئ .env بأسرار عشوائية، يبني، يرحّل القاعدة، يشغّل الخدمات، وينشئ مدير النظام.
# الاستخدام:  scripts/linux/install.sh clinic.example.com
set -Eeuo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
DOMAIN="${1:?الاستخدام: install.sh your.domain.com}"
command -v docker >/dev/null || { echo "Docker غير مثبّت. شغّل harden_server.sh أولاً"; exit 1; }
rand() { head -c 48 /dev/urandom | base64 | tr -d '/+=\n' | head -c "$1"; }

if [[ ! -f .env ]]; then
  SECRET="$(rand 64)"; DBPASS="$(rand 32)"; ADMIN_PATH="ops-$(rand 8 | tr 'A-Z' 'a-z')/"
  cat > .env <<EOF
DJANGO_SECRET_KEY=${SECRET}
DJANGO_SETTINGS_MODULE=config.settings.production
DJANGO_TIME_ZONE=Asia/Damascus
DOMAIN=${DOMAIN}
DJANGO_ALLOWED_HOSTS=${DOMAIN}
DJANGO_CSRF_TRUSTED_ORIGINS=https://${DOMAIN}
DJANGO_SECURE_SSL_REDIRECT=True
DJANGO_HSTS_SECONDS=31536000
DB_NAME=mcms_db
DB_USER=mcms_user
DB_PASSWORD=${DBPASS}
GUNICORN_WORKERS=3
MCMS_IDLE_TIMEOUT_MINUTES=30
MCMS_ADMIN_URL=${ADMIN_PATH}
MCMS_CSP_MODE=enforce
MCMS_REQUIRE_2FA_ROLES=ADMIN
MCMS_REMINDER_BACKEND=console
BACKUP_KEEP_DAYS=14
RADIOLOGY_CLAMAV_HOST=
EOF
  chmod 600 .env
  echo "تم إنشاء .env (مسار لوحة Django الإدارية: /${ADMIN_PATH})"
fi

COMPOSE="docker compose -f docker-compose.yml -f docker-compose.caddy.yml"
mkdir -p backups && chmod 700 backups
$COMPOSE build
$COMPOSE up -d db
$COMPOSE --profile release run --rm release
$COMPOSE up -d
echo
read -r -p "اسم مستخدم مدير النظام: " ADMIN_USER
$COMPOSE exec web python manage.py createsuperuser --username "$ADMIN_USER" || true
echo "جاهز: https://${DOMAIN}/   (الشهادة تُصدر تلقائياً خلال دقيقة)"
echo "تحقّق:  curl -fsS https://${DOMAIN}/readyz/"
