FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY manage.py ./
COPY tracker/ ./tracker/
COPY web/ ./web/
CMD ["sh", "-c", "python manage.py migrate && gunicorn tracker.wsgi:application --bind 0.0.0.0:${PORT:-8000} --access-logfile - --access-logformat '%(m)s %(U)s %(s)s %(L)s'"]
