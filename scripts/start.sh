#!/bin/sh
# Container start command used on Render: apply migrations, make sure the first platform admin exists, serve.
set -e
python manage.py migrate --noinput
python manage.py bootstrap_platform_admin
exec gunicorn config.wsgi:application \
    --bind "0.0.0.0:${PORT:-8000}" \
    --workers "${WEB_CONCURRENCY:-2}" \
    --timeout 120 \
    --access-logfile -
