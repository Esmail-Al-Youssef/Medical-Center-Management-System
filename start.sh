#!/usr/bin/env bash
# Supplementary local launcher for Linux/macOS. PostgreSQL role/database must already exist.
set -Eeuo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"
fail() { printf '\n[ERROR] %s\n' "$1" >&2; exit 1; }

command -v python3 >/dev/null 2>&1 || fail 'Python 3 not found. Install Python 3.11+.'
python3 - <<'PY' || exit 1
import sys
if sys.version_info < (3, 11):
    raise SystemExit("Python 3.11+ is required; found " + sys.version.split()[0])
print("[OK] Python", sys.version.split()[0])
PY

if [[ ! -x venv/bin/python ]]; then
  if [[ -d venv ]]; then mv venv "venv.broken.$(date +%Y%m%d-%H%M%S)"; fi
  python3 -m venv venv || fail 'Could not create venv.'
fi
venv/bin/python -m pip --version || fail 'pip is unavailable in the virtual environment.'
venv/bin/python -m pip install -r requirements.txt || fail 'requirements installation failed.'
venv/bin/python -m pip check || fail 'pip dependency conflict detected.'

if [[ ! -f .env ]]; then
  cp .env.example .env
  SECRET="$(venv/bin/python -c 'from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())')"
  DBPASS="$(venv/bin/python -c 'import secrets; print(secrets.token_urlsafe(32))')"
  SECRET_KEY_VALUE="$SECRET" DB_PASSWORD_VALUE="$DBPASS" venv/bin/python - <<'PY'
import os
from pathlib import Path
p = Path('.env')
s = p.read_text(encoding='utf-8')
s = s.replace('DJANGO_SECRET_KEY=replace-this-with-a-long-random-secret-key', 'DJANGO_SECRET_KEY=' + os.environ['SECRET_KEY_VALUE'])
s = s.replace('DB_PASSWORD=replace-with-a-strong-local-password', 'DB_PASSWORD=' + os.environ['DB_PASSWORD_VALUE'])
p.write_text(s, encoding='utf-8')
os.chmod(p, 0o600)
PY
  printf '\n[IMPORTANT] Created .env. For an existing PostgreSQL role, set its real password in .env before continuing.\n'
fi
chmod 600 .env || fail 'Could not restrict .env permissions to the current user.'

venv/bin/python - <<'PY' || fail 'Missing required .env values; edit .env and retry.'
from dotenv import dotenv_values
v = dotenv_values('.env')
for k in ('DJANGO_SECRET_KEY','DB_NAME','DB_USER','DB_PASSWORD','DB_HOST','DB_PORT'):
    if not v.get(k) or str(v[k]).startswith('replace-'):
        raise SystemExit(f'Missing or placeholder environment value: {k}')
if v.get('DB_HOST') not in ('127.0.0.1','localhost','::1'):
    raise SystemExit('DB_HOST must be local. Do not expose PostgreSQL to the Internet.')
PY

command -v psql >/dev/null 2>&1 || fail 'psql was not found; install PostgreSQL client tools.'
venv/bin/python - <<'PY' || fail 'PostgreSQL connection failed. Verify credentials, database, and btree_gist extension.'
from dotenv import dotenv_values
import os, subprocess, sys
v=dotenv_values('.env')
env=os.environ.copy(); env['PGPASSWORD']=str(v['DB_PASSWORD'])
args=['psql','-X','-U',str(v['DB_USER']),'-h',str(v['DB_HOST']),'-p',str(v['DB_PORT']),'-d',str(v['DB_NAME']),'-tAc',"SELECT CASE WHEN EXISTS (SELECT 1 FROM pg_extension WHERE extname='btree_gist') THEN 1 ELSE 0 END;"]
r=subprocess.run(args,env=env,text=True,capture_output=True)
if r.returncode or r.stdout.strip() != '1':
    print(r.stderr or 'Connection/extension check failed.',file=sys.stderr); raise SystemExit(1)
PY

venv/bin/python manage.py check || fail 'Django system check failed.'
venv/bin/python manage.py makemigrations --check --dry-run || fail 'Migration drift detected.'
# Existing DB with pending migrations: must be explicitly designated development and a verified backup must succeed first.
if ! venv/bin/python manage.py migrate --check >/dev/null 2>&1; then
  venv/bin/python - <<'PY' || fail 'Refusing to migrate an existing database automatically (needs MCMS_DB_ROLE=development in .env and a verified pg_dump backup).'
import os, subprocess, sys, datetime
from pathlib import Path
from dotenv import dotenv_values
v = dotenv_values('.env'); env = os.environ.copy(); env['PGPASSWORD'] = str(v['DB_PASSWORD'])
base = ['-U', str(v['DB_USER']), '-h', str(v['DB_HOST']), '-p', str(v['DB_PORT'])]
def run(q):
    return subprocess.run(['psql', '-X', *base, '-d', str(v['DB_NAME']), '-tAc', q], env=env, text=True, capture_output=True)
r = run("SELECT CASE WHEN to_regclass('public.django_migrations') IS NULL THEN 0 ELSE 1 END;")
if r.returncode:
    print('Cannot inspect the database state; refusing to migrate (fail closed).', file=sys.stderr); sys.exit(1)
if r.stdout.strip() == '0':
    sys.exit(0)  # fresh database: nothing to protect
r = run("SELECT CASE WHEN EXISTS (SELECT 1 FROM django_migrations) THEN 1 ELSE 0 END;")
if r.returncode:
    print('Cannot inspect the database state; refusing to migrate (fail closed).', file=sys.stderr); sys.exit(1)
if r.stdout.strip() != '1':
    sys.exit(0)  # empty migrations table: nothing to protect
if v.get('MCMS_DB_ROLE') != 'development':
    print('Existing database with data: set MCMS_DB_ROLE=development in .env only if it really is a development DB.', file=sys.stderr); sys.exit(1)
Path('backups').mkdir(exist_ok=True)
out = Path('backups') / ('pre_migrate_' + datetime.datetime.now().strftime('%Y%m%d-%H%M%S') + '.dump')
d = subprocess.run(['pg_dump', '-w', '-Fc', *base, '-f', str(out), str(v['DB_NAME'])], env=env)
c = subprocess.run(['pg_restore', '--list', str(out)], env=env, capture_output=True)
if d.returncode or c.returncode or out.stat().st_size < 1024:
    print('Backup failed/unverifiable.', file=sys.stderr); sys.exit(1)
print('[OK] verified backup:', out)
PY
fi
venv/bin/python manage.py migrate --noinput || fail 'Migration application failed. If it mentions branches without a hospital: venv/bin/python manage.py assign_legacy_hospital --name "Hospital name" then rerun.'
venv/bin/python manage.py createcachetable || fail 'createcachetable failed.'
venv/bin/python manage.py load_interactions || fail 'load_interactions failed.'
venv/bin/python scripts/static_audit.py || fail 'Static source audit failed.'
venv/bin/python scripts/audit_urls.py || fail 'URL audit failed.'
venv/bin/python scripts/check_template_balance.py || fail 'Template balance check failed.'
venv/bin/python scripts/check_po_coverage.py || fail 'Translation coverage check failed.'
venv/bin/python manage.py install_db_guards || fail 'Installing database guards failed.'

if [[ "${1:-}" != "--setup-only" ]]; then
  printf '\nChoose run mode:\n  [1] Local run (http://127.0.0.1:8000/)\n  [2] Public temporary link (not supported by this Linux launcher; use Windows run_tunnel.bat)\n  [3] Prepare the environment only (do not start the server)\n'
  read -r -p 'Type 1, 2 or 3 (Enter = 1): ' RUN_MODE
  if [[ "$RUN_MODE" == "2" ]]; then echo 'Public link is Windows-only here. Continuing with local run.'; fi
  if [[ "$RUN_MODE" == "3" ]]; then SETUP_ONLY=1; fi
fi
[[ -f BUILD_ID.txt ]] && echo "Build: $(head -n1 BUILD_ID.txt)"
# Tests: Enter skips them (even on the first run); R runs both groups. Environment/database checks above are never skipped.
GATE="$(venv/bin/python scripts/test_gate.py status)"
if [[ "$(printf '%s\n' "$GATE" | head -n1)" != "NONE" ]]; then printf '%s\n' "$GATE" | tail -n +2; else echo 'No previous test-pass record for this version.'; fi
echo 'Press Enter to skip the tests and continue (tests stay NOT run; no success is recorded).'
echo 'Type Q for the quick check (strict security group only, ~2 minutes).'
read -r -p 'Or type R for the full suite (strict + compat, much slower): ' ANSWER
if [[ "$ANSWER" =~ ^[Rr]$ ]]; then TEST_MODE=1; elif [[ "$ANSWER" =~ ^[Qq]$ ]]; then TEST_MODE=2; else TEST_MODE=3; fi
TEST_ENV=()
if [[ "$TEST_MODE" == "3" ]]; then
  echo '[SKIP] Tests skipped (Enter). No test success is recorded for this run.'
else
  # The limited application role has no CREATEDB. Tests need a separate test account (never written to .env, never granted to the app role).
  HAS_CREATEDB="$(venv/bin/python - <<'PY'
import os, subprocess
from dotenv import dotenv_values
v = dotenv_values('.env'); env = os.environ.copy(); env['PGPASSWORD'] = str(v.get('DB_PASSWORD', ''))
r = subprocess.run(['psql', '-w', '-X', '-U', str(v['DB_USER']), '-h', str(v['DB_HOST']), '-p', str(v['DB_PORT']), '-d', str(v['DB_NAME']), '-tAc',
                    'SELECT rolcreatedb FROM pg_roles WHERE rolname = current_user;'], env=env, text=True, capture_output=True)
print(r.stdout.strip() if r.returncode == 0 else 'f')
PY
)"
  if [[ "$HAS_CREATEDB" != "t" ]]; then
    echo 'The application role has no CREATEDB and will not be granted it.'
    TUSER="${MCMS_TEST_DB_USER:-}"
    TPASS="${MCMS_TEST_DB_PASSWORD:-}"
    if [[ -z "$TUSER" ]]; then read -r -p 'PostgreSQL test account with CREATEDB (separate from the app role): ' TUSER; fi
    if [[ -z "$TUSER" ]]; then fail 'You chose to run tests but gave no test account. Rerun and press Enter to skip them. Server not started.'; fi
    if [[ -z "$TPASS" ]]; then read -r -s -p 'Test account password (not stored): ' TPASS; echo; fi
    TEST_ENV=(env "DB_USER=$TUSER" "DB_PASSWORD=$TPASS")
  fi
  mkdir -p .runtime
  set +e
  ${TEST_ENV[@]+"${TEST_ENV[@]}"} env MCMS_STRICT_TESTS=1 venv/bin/python manage.py test --noinput --tag strict 2>&1 | tee .runtime/last_test_run_strict.log
  CODE_STRICT="${PIPESTATUS[0]}"
  CODE_COMPAT=0
  if [[ "$TEST_MODE" == "1" ]]; then
    ${TEST_ENV[@]+"${TEST_ENV[@]}"} env -u MCMS_STRICT_TESTS venv/bin/python manage.py test --noinput --exclude-tag strict 2>&1 | tee .runtime/last_test_run_compat.log
    CODE_COMPAT="${PIPESTATUS[0]}"
  fi
  set -e
  [[ "$CODE_STRICT" == "0" && "$CODE_COMPAT" == "0" ]] || fail 'Django tests failed. Server not started. (Rerun and press Enter to skip tests.)'
  venv/bin/python scripts/test_gate.py record strict .runtime/last_test_run_strict.log || fail 'Strict group not recorded (failure, skipped test, or zero tests).'
  if [[ "$TEST_MODE" == "1" ]]; then
    venv/bin/python scripts/test_gate.py record compat .runtime/last_test_run_compat.log || fail 'Compat group not recorded (failure, skipped test, or zero tests).'
  fi
fi

if [[ "${SETUP_ONLY:-0}" == "1" || "${1:-}" == "--setup-only" ]]; then echo '[DONE] Environment prepared. Server not started.'; exit 0; fi
printf '\nLocal URL: http://127.0.0.1:8000/\n'
printf 'Development only. Do not use public tunnel or real patient data with this launcher.\n'
exec venv/bin/python manage.py runserver 127.0.0.1:8000 --noreload
