# Production image. Pin the Python minor version for repeatable deployments.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    DJANGO_SETTINGS_MODULE=config.settings.production

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends libpq5 curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt requirements-linux.txt ./
RUN python -m pip install --upgrade pip \
    && pip install -r requirements-linux.txt

COPY . .
RUN addgroup --system --gid 10001 medical \
    && adduser --system --uid 10001 --ingroup medical --home /app medical \
    && mkdir -p /app/staticfiles /app/media \
    && chown -R medical:medical /app

USER medical
EXPOSE 8000

# Migrations are intentionally NOT run automatically at container startup.
# Apply them as an explicit, backed-up release operation.
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
  CMD sh -c 'curl -fsS -H "Host: $(echo "$DJANGO_ALLOWED_HOSTS" | cut -d, -f1)" http://127.0.0.1:8000/healthz/ >/dev/null || exit 1'

CMD ["sh", "-c", "python manage.py collectstatic --noinput && exec gunicorn config.wsgi:application --bind 0.0.0.0:8000 --workers ${GUNICORN_WORKERS:-3} --threads ${GUNICORN_THREADS:-2} --worker-class gthread --worker-tmp-dir /dev/shm --max-requests 1000 --max-requests-jitter 100 --timeout ${GUNICORN_TIMEOUT:-60} --access-logfile - --error-logfile -"]
