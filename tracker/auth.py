import json
import logging
import secrets
from datetime import timedelta
from hashlib import sha256
from smtplib import SMTPException
from urllib.error import URLError
from urllib.request import Request, urlopen
from uuid import uuid4

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.core import signing
from django.core.exceptions import ValidationError
from django.core.mail import send_mail
from django.core.validators import validate_email
from django.db import IntegrityError
from django.db.models import F, Q
from django.utils.timezone import now

from .models import DemoAccount, Worker

logger = logging.getLogger(__name__)

DEMO_GUARDIAN = "00000000-0000-4000-8000-000000000013"
DEMO_WORKER = "00000000-0000-4000-8000-000000000014"
DEMO_ADMIN = "00000000-0000-4000-8000-000000000015"


class APIError(Exception):
    def __init__(self, message, status=400):
        self.message = message
        self.status = status


def send_notice(email, subject, message):
    if not settings.DEMO and settings.BREVO_API_KEY and settings.BREVO_FROM_EMAIL:
        payload = {"sender": {"email": settings.BREVO_FROM_EMAIL},
                   "to": [{"email": email}], "subject": subject, "textContent": message}
        request = Request("https://api.brevo.com/v3/smtp/email", data=json.dumps(payload).encode(),
                          headers={"api-key": settings.BREVO_API_KEY, "Content-Type": "application/json"},
                          method="POST")
        try:
            with urlopen(request, timeout=settings.EMAIL_TIMEOUT):
                return
        except (URLError, OSError) as exc:
            logger.warning("Transactional email failed (%s).", type(exc).__name__)
            raise APIError("Email delivery is unavailable. Try requesting a new code later.", 503) from None
    if not settings.DEMO and not settings.EMAIL_HOST:
        raise APIError("Email delivery is unavailable. Try requesting a new code later.", 503)
    try:
        send_mail(subject, message, settings.DEFAULT_FROM_EMAIL, [email])
    except (OSError, SMTPException):
        raise APIError("Email delivery is unavailable.", 503) from None


def viewer(request):
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise APIError("Sign in to continue.", 401)
    try:
        uid, version = signing.loads(token, salt="tracker-session", max_age=8 * 3600)
    except (signing.BadSignature, ValueError, TypeError):
        raise APIError("Your session has expired. Sign in again.", 401) from None
    account = DemoAccount.objects.filter(uuid=uid, confirmed=True, session_version=version).first()
    if account is None:
        raise APIError("Your session has expired. Sign in again.", 401)
    request.account = account
    return uid, Worker.objects.filter(pk=uid, active=True).first()


def password_value(data):
    password = data.get("password", "")
    if not isinstance(password, str) or not 8 <= len(password) <= 72:
        raise APIError("Enter a password with 8 to 72 characters.")
    return password


def credentials(data, needs_password):
    email = data.get("email", "")
    if not isinstance(email, str) or len(email) > 254:
        raise APIError("Enter a valid email address.")
    email = email.strip().lower()
    try:
        validate_email(email)
    except ValidationError:
        raise APIError("Enter a valid email address.") from None
    return email, password_value(data) if needs_password else ""


def password_reset(data):
    token = data.get("token", "")
    if not isinstance(token, str) or len(token) != 43:
        raise APIError("This reset link is invalid or expired.")
    digest = sha256(token.encode()).hexdigest()
    updated = DemoAccount.objects.filter(reset_digest=digest, reset_expires__gt=now()).update(
        password=make_password(password_value(data)), reset_digest="", reset_expires=None,
        session_version=F("session_version") + 1,
    )
    if not updated:
        raise APIError("This reset link is invalid or expired.")
    return {"message": "Password changed. Sign in with your new password."}


def authenticate(action, data):
    if action == "reset":
        return password_reset(data)
    email, password = credentials(data, action in ("signup", "login"))
    if action == "signup":
        account_type = data.get("account_type", "")
        if account_type not in ("", *DemoAccount.AccountType.values):
            raise APIError("Choose Patient or Guardian.")
        account = DemoAccount.objects.filter(email=email).first()
        if account is None:
            try:
                account = DemoAccount.objects.create(email=email, uuid=uuid4(),
                                                     password=make_password(password), account_type=account_type)
            except IntegrityError:
                account = DemoAccount.objects.filter(email=email).first()
                if account is None:
                    raise
    else:
        account = DemoAccount.objects.filter(email=email).first()
    if action == "login":
        if not account:
            make_password(password)
        if not account or not check_password(password, account.password):
            raise APIError("The email or password is incorrect.")
        if not account.confirmed:
            raise APIError("Confirm your email before signing in.")
        token = signing.dumps([str(account.uuid), account.session_version], salt="tracker-session")
        return {"access_token": token}
    if action == "confirm":
        if not account or account.confirmed or not account.confirmation:
            raise APIError("The code is invalid or expired. Request a new code.")
        try:
            code = signing.loads(account.confirmation, salt="tracker-confirmation", max_age=600)
        except signing.BadSignature:
            raise APIError("The code is invalid or expired. Request a new code.") from None
        submitted = str(data.get("code", ""))
        if not submitted.isascii() or not secrets.compare_digest(code, submitted):
            raise APIError("The code is invalid or expired. Request a new code.")
        DemoAccount.objects.filter(pk=account.pk, confirmation=account.confirmation).update(
            confirmed=True, confirmation="")
        return {"message": "Email confirmed. You can now sign in."}
    if action == "forgot":
        result = {"message": "If that account exists, a reset link will be sent."}
    else:
        result = {"message": "If confirmation is needed, check your inbox for a code."}
    if not account or account.confirmed != (action == "forgot"):
        return result
    current = now()
    reserved = DemoAccount.objects.filter(pk=account.pk)
    if not settings.DEMO:
        reserved = reserved.filter(Q(mail_at__isnull=True) | Q(mail_at__lt=current - timedelta(minutes=1)))
    if not reserved.update(mail_at=current):
        return result
    if action == "forgot":
        token = secrets.token_urlsafe(32)
        DemoAccount.objects.filter(pk=account.pk).update(
            reset_digest=sha256(token.encode()).hexdigest(), reset_expires=current + timedelta(minutes=30))
        link = settings.TRACKER_ORIGIN.rstrip("/") + "/reset-password#token=" + token
        send_notice(email, "Reset your tracker password", "Use this link within 30 minutes: " + link)
        if settings.DEMO:
            result["demo_reset_path"] = "/reset-password#token=" + token
    else:
        code = f"{secrets.randbelow(1000000):06}"
        DemoAccount.objects.filter(pk=account.pk).update(
            confirmation=signing.dumps(code, salt="tracker-confirmation"))
        send_notice(email, "Confirm your tracker account", "Your confirmation code is " + code)
        if settings.DEMO:
            result["demo_code"] = code
    return result
