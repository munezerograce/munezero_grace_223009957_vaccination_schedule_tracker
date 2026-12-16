import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DEMO = os.environ.get("TRACKER_DEMO") == "1"
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY") or ("fictional-local-demo-only" if DEMO else "")
if not SECRET_KEY:
    raise RuntimeError("Set DJANGO_SECRET_KEY.")
DEBUG = False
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
        "NAME": os.environ.get("MONGODB_DATABASE", "vaccination_tracker"),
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
SUPABASE_URL = os.environ.get("SUPABASE_URL", "").rstrip("/")
SUPABASE_KEY = os.environ.get("SUPABASE_PUBLISHABLE_KEY", "")
TRACKER_ORIGIN = os.environ.get("TRACKER_ORIGIN") or os.environ.get("RENDER_EXTERNAL_URL") or "http://127.0.0.1:8000"
if not DEMO:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_SSL_REDIRECT = True
    SECURE_HSTS_SECONDS = 3600
