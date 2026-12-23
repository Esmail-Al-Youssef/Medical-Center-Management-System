#!/usr/bin/env bash
set -Eeuo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT_DIR"

if [[ ! -f .env ]]; then echo "ERROR: .env not found" >&2; exit 1; fi
read_env_value() {
  local key="$1" value
  value="$(grep -E "^${key}=" .env | tail -n 1 | cut -d= -f2- || true)"
  value="${value%\"}"; value="${value#\"}"
  value="${value%\'}"; value="${value#\'}"
  printf '%s' "$value"
}
DB_NAME="$(read_env_value DB_NAME)"
DB_USER="$(read_env_value DB_USER)"
: "${DB_NAME:?DB_NAME is required in .env}"
: "${DB_USER:?DB_USER is required in .env}"

STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT_DIR="${BACKUP_DIR:-$ROOT_DIR/backups}"
mkdir -p "$OUT_DIR"
chmod 700 "$OUT_DIR"
DB_FILE="$OUT_DIR/${DB_NAME}_${STAMP}.dump"
MEDIA_FILE="$OUT_DIR/media_${STAMP}.tar.gz"

cleanup() { unset DB_PASSWORD; }
trap cleanup EXIT

docker compose exec -T db pg_dump -U "$DB_USER" -d "$DB_NAME" -Fc --no-owner --no-acl > "$DB_FILE"
test -s "$DB_FILE"
docker compose exec -T web sh -c 'tar -C /app -czf - media' > "$MEDIA_FILE"
test -s "$MEDIA_FILE"
chmod 600 "$DB_FILE" "$MEDIA_FILE"
echo "Database backup: $DB_FILE"
echo "Media backup:    $MEDIA_FILE"
echo "Restore must be tested against an isolated empty database before production use."
