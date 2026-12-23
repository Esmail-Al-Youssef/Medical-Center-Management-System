#!/usr/bin/env bash
# تحديث آمن: نسخة احتياطية ← بناء ← ترحيل ← إعادة تشغيل ← فحص الجاهزية.
set -Eeuo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
COMPOSE="docker compose -f docker-compose.yml -f docker-compose.caddy.yml"
scripts/linux/backup_docker.sh
$COMPOSE build
$COMPOSE --profile release run --rm release
$COMPOSE up -d
sleep 8
DOMAIN="$(grep -E '^DOMAIN=' .env | cut -d= -f2-)"
curl -fsS "https://${DOMAIN}/readyz/" && echo && echo "تم التحديث بنجاح."
