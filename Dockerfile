# Imagen de la web (Django + gunicorn). Funciona en ARM (Oracle Ampere) y x86.
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .

# CSS/JS/fuentes con hash y precomprimidos (Brotli + gzip). Los valores son de relleno: en la
# construcción no se conecta a ninguna base de datos.
RUN SECRET_KEY=construccion ALLOWED_HOSTS=localhost DATABASE_URL=sqlite:///tmp/x.sqlite3 \
    USE_CLOUD_STORAGE=False python manage.py collectstatic --no-input \
    && useradd --create-home --uid 1000 univoz \
    && mkdir -p /app/media && chown -R univoz /app/media

USER univoz
EXPOSE 8000
CMD ["gunicorn", "config.wsgi"]
