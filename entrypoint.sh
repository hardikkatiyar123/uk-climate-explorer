#!/bin/sh
# Container start-up: prepare the database, load data once, start the web server.
set -e

echo "Applying database migrations..."
python manage.py migrate --noinput

# Download the Met Office data in the background, so the website starts
# straight away (the page shows a notice until data arrives). Only datasets
# that are not in the database yet are downloaded, so a failed download is
# retried automatically on the next start.
if [ "${LOAD_DATA_ON_START:-true}" = "true" ]; then
  echo "Loading any missing Met Office data in the background..."
  python manage.py load_metoffice --all --only-missing &
fi

# Optionally create an admin user from environment variables.
if [ -n "${DJANGO_SUPERUSER_USERNAME:-}" ] && [ -n "${DJANGO_SUPERUSER_PASSWORD:-}" ]; then
  python manage.py createsuperuser --noinput --email "${DJANGO_SUPERUSER_EMAIL:-admin@example.com}" 2>/dev/null \
    || echo "Admin user already exists."
fi

echo "Starting Gunicorn on port ${PORT:-8000}..."
exec gunicorn config.wsgi:application \
  --bind "0.0.0.0:${PORT:-8000}" \
  --workers "${WEB_CONCURRENCY:-2}" \
  --timeout 120 \
  --access-logfile -
