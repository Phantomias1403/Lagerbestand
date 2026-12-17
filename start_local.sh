#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
export ENV=local DJANGO_DEBUG=1 DB_ENGINE=django.db.backends.sqlite3
export DB_NAME="${LOCAL_DB:-$PWD/db.sqlite3}"
if [[ ! -e "$DB_NAME" && -e lagerbestand_site/db.sqlite3 && -z "${LOCAL_DB:-}" ]]; then
  export DB_NAME="$PWD/lagerbestand_site/db.sqlite3"
fi
if [[ ! -d .lager-venv ]]; then python3 -m venv .lager-venv; fi
py=.lager-venv/bin/python
if [[ ! -x "$py" ]]; then echo "Bitte .lager-venv prüfen." >&2; exit 1; fi
"$py" -m pip install -r requirements.txt
"$py" lagerbestand_site/manage.py migrate --noinput
exec "$py" lagerbestand_site/manage.py runserver "${RUNSERVER_ADDR_PORT:-127.0.0.1:8000}"
