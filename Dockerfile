FROM node:22-bookworm-slim AS frontend
WORKDIR /app/frontend
COPY frontend/package*.json ./
RUN npm install --no-audit --no-fund
COPY frontend/ ./
ENV NEXT_TELEMETRY_DISABLED=1
RUN npm run build

FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY manage.py ./
COPY tracker/ ./tracker/
COPY web/ ./web/
COPY supabase/ ./supabase/
COPY --from=frontend /app/frontend/out ./frontend/out
CMD ["sh", "-c", "python manage.py migrate && gunicorn tracker.wsgi:application --bind 0.0.0.0:${PORT:-8000} --access-logfile /dev/null"]
