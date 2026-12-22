#!/bin/sh
set -eu
# Com o SQLite temporário, cookies antigos não devem identificar novos leitores.
export FLASK_SECRET_KEY="$(python -c 'import secrets; print(secrets.token_hex(32))')"
exec gunicorn --workers 1 --threads 4 --bind "0.0.0.0:${PORT:-5000}" wsgi:app
