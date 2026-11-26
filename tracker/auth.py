import json
import secrets
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import uuid4

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.core import signing
from django.core.exceptions import ValidationError
from django.core.validators import validate_email

from .models import DemoAccount, Worker

DEMO_GUARDIAN = "00000000-0000-4000-8000-000000000013"
DEMO_WORKER = "00000000-0000-4000-8000-000000000014"


class APIError(Exception):
    def __init__(self, message, status=400):
        self.message = message
        self.status = status


def provider(path, data=None, token=None):
    if not settings.SUPABASE_URL.startswith("https://") or not settings.SUPABASE_KEY:
        raise APIError("Account service is unavailable.", 503)
    headers = {"apikey": settings.SUPABASE_KEY, "Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    request = Request(settings.SUPABASE_URL + "/auth/v1/" + path, json.dumps(data).encode() if data is not None else None, headers)
    try:
        with urlopen(request, timeout=8) as response:
            raw = response.read()
            return json.loads(raw) if raw else {}
    except HTTPError as exc:
        try:
            code = json.load(exc).get("error_code")
        except (ValueError, AttributeError):
            code = None
        if exc.code == 429:
            raise APIError("Too many attempts. Try again later.", 429)
        if exc.code >= 500:
            raise APIError("Account service is unavailable. Try again later.", 503)
        if path == "user":
            raise APIError("Your session has expired. Sign in again.", 401)
        if code == "email_not_confirmed":
            raise APIError("Confirm your email before signing in.")
        messages = {"verify": "The code is invalid or expired. Request a new code.",
                    "signup": "Could not create the account. Check the email and password.",
                    "resend": "Could not resend the code. Check the email and try again."}
        raise APIError(messages.get(path, "The email or password is incorrect."))
    except (URLError, TimeoutError):
        raise APIError("Account service is unavailable. Try again later.", 503)


def viewer(request):
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise APIError("Sign in to continue.", 401)
    if settings.DEMO:
        try:
            uid = signing.loads(token, salt="tracker-demo-session", max_age=8 * 3600)
        except signing.BadSignature:
            raise APIError("Your session has expired. Sign in again.", 401)
    else:
        user = provider("user", token=token)
        uid = user.get("id")
        if not uid or not user.get("email_confirmed_at"):
            raise APIError("Sign in with a confirmed account.", 401)
    return uid, Worker.objects.filter(pk=uid).first()


def credentials(data, needs_password):
    email = data.get("email", "")
    if not isinstance(email, str) or len(email) > 254:
        raise APIError("Enter a valid email address.")
    email = email.strip().lower()
    try:
        validate_email(email)
    except ValidationError:
        raise APIError("Enter a valid email address.")
    password = data.get("password", "")
    if needs_password and (not isinstance(password, str) or not 8 <= len(password) <= 72):
        raise APIError("Enter a password with 8 to 72 characters.")
    return email, password


def demo_auth(action, email, password, data):
    if action == "signup":
        account, _ = DemoAccount.objects.get_or_create(
            email=email, defaults={"uuid": uuid4(), "password": make_password(password)})
    else:
        account = DemoAccount.objects.filter(email=email).first()
    if action == "login":
        if not account or not check_password(password, account.password):
            raise APIError("The email or password is incorrect.")
        if not account.confirmed:
            raise APIError("Confirm your email before signing in.")
        return {"access_token": signing.dumps(str(account.uuid), salt="tracker-demo-session")}
    if action == "confirm":
        if not account or account.confirmed or not account.confirmation:
            raise APIError("The code is invalid or expired. Request a new code.")
        try:
            code = signing.loads(account.confirmation, salt="tracker-demo-code", max_age=600)
        except signing.BadSignature:
            raise APIError("The code is invalid or expired. Request a new code.")
        if not secrets.compare_digest(code, str(data.get("code", ""))):
            raise APIError("The code is invalid or expired. Request a new code.")
        account.confirmed = True
        account.confirmation = ""
        account.save(update_fields=["confirmed", "confirmation"])
        return {"message": "Email confirmed. You can now sign in."}
    result = {"message": "If confirmation is needed, check your inbox for a code."}
    if account and not account.confirmed:
        code = f"{secrets.randbelow(1000000):06}"
        account.confirmation = signing.dumps(code, salt="tracker-demo-code")
        account.save(update_fields=["confirmation"])
        result["demo_code"] = code
    return result


def authenticate(action, data):
    email, password = credentials(data, action in ("signup", "login"))
    if settings.DEMO:
        return demo_auth(action, email, password, data)
    if action == "login":
        session = provider("token?grant_type=password", {"email": email, "password": password})
        return {"access_token": session["access_token"]}
    if action == "confirm":
        code = str(data.get("code", ""))
        if not 6 <= len(code) <= 10 or not code.isascii() or not code.isdigit():
            raise APIError("Enter the code from your confirmation email.")
        provider("verify", {"email": email, "token": code, "type": "email"})
        return {"message": "Email confirmed. You can now sign in."}
    if action == "signup":
        provider("signup", {"email": email, "password": password})
    else:
        provider("resend", {"email": email, "type": "signup"})
    return {"message": "If confirmation is needed, check your inbox for a code."}
