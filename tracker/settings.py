import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DEMO = os.environ.get("TRACKER_DEMO") == "1"
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY") or ("fictional-local-demo-only" if DEMO else "")
if not SECRET_KEY:
    raise RuntimeError("Set DJANGO_SECRET_KEY.")
DEBUG = False
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"stderr": {"class": "logging.StreamHandler"}},
    "loggers": {"django.request": {"handlers": ["stderr"], "level": "ERROR", "propagate": False}},
}
hosts = os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")
ALLOWED_HOSTS = [host.strip() for host in hosts if host.strip()]
if os.environ.get("RENDER_EXTERNAL_HOSTNAME"):
    ALLOWED_HOSTS.append(os.environ["RENDER_EXTERNAL_HOSTNAME"])
if DEMO:
    DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": BASE_DIR / "demo.sqlite3", "OPTIONS": {"transaction_mode": "IMMEDIATE"}}}
else:
    DATABASES = {"default": {
        "ENGINE": "django_mongodb_backend",
        "HOST": os.environ["MONGODB_URI"],
        "NAME": os.environ.get("MONGODB_DATABASE", "vaccination_schedule_tracker"),
    }}
    MIGRATION_MODULES = {"tracker": "tracker.mongo_migrations"}
INSTALLED_APPS = ["tracker"]
ROOT_URLCONF = "tracker.urls"
MIDDLEWARE = ["tracker.views.BrowserHeaders"]
USE_TZ = True
TIME_ZONE = "Africa/Kigali"
DEFAULT_AUTO_FIELD = (
    "django.db.models.BigAutoField" if DEMO else "django_mongodb_backend.fields.ObjectIdAutoField"
)
TRACKER_ORIGIN = os.environ.get("TRACKER_ORIGIN") or os.environ.get("RENDER_EXTERNAL_URL") or "http://127.0.0.1:8000"
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend" if DEMO else "django.core.mail.backends.smtp.EmailBackend"
EMAIL_HOST = os.environ.get("SMTP_HOST", "")
EMAIL_PORT = int(os.environ.get("SMTP_PORT", "587"))
EMAIL_HOST_USER = os.environ.get("SMTP_USER", "")
EMAIL_HOST_PASSWORD = os.environ.get("SMTP_PASSWORD", "")
EMAIL_USE_TLS = os.environ.get("SMTP_USE_TLS", "1") == "1"
EMAIL_TIMEOUT = 10
BREVO_API_KEY = os.environ.get("BREVO_API_KEY", "")
BREVO_FROM_EMAIL = os.environ.get("BREVO_FROM_EMAIL", "")
DEFAULT_FROM_EMAIL = os.environ.get("SMTP_FROM", "tracker@demo.example")
if not DEMO:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_SSL_REDIRECT = True
    SECURE_HSTS_SECONDS = 3600
