web: gunicorn ${GUNICORN_APP:-config.asgi}:application
release: python manage.py migrate --no-input
