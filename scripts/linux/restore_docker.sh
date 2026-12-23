#!/usr/bin/env bash
set -Eeuo pipefail

if [[ $# -ne 2 ]]; then
  echo "Usage: $0 <database.dump> <media.tar.gz>" >&2
  exit 2
fi
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT_DIR"
[[ -f .env ]] || { echo "ERROR: .env not found" >&2; exit 1; }
[[ -s "$1" && -s "$2" ]] || { echo "ERROR: backup files missing or empty" >&2; exit 1; }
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

cat <<'WARN'
WARNING: This operation is destructive to the target database contents.
Use ONLY a separately-created EMPTY recovery database. Do not point this
script at the live production database. Confirm by typing RESTORE.
WARN
read -r CONFIRM
[[ "$CONFIRM" == "RESTORE" ]] || { echo "Cancelled"; exit 1; }

docker compose exec -T db pg_restore --exit-on-error --single-transaction --no-owner --no-acl -U "$DB_USER" -d "$DB_NAME" < "$1"
# Media restore is extracted only into the persistent media volume.
docker compose exec -T web sh -c 'tar -C /app -xzf -' < "$2"
echo "Restore commands completed. Run Django checks and verify records/files before use."
