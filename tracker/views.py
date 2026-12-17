import json
from datetime import date, datetime, timedelta
from functools import wraps
from uuid import UUID

from django.conf import settings
from django.db import IntegrityError
from django.db.models import Count, Q
from django.http import FileResponse, Http404, JsonResponse
from django.utils.timezone import is_naive, localdate, make_aware, now

from .auth import APIError, authenticate, send_notice, viewer
from .database import RecordId, public_id, transaction
from .models import Appointment, Child, Correction, DemoAccount, Dose, GuardianShare, Schedule, Vaccine, Worker


class BrowserHeaders:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        response["Referrer-Policy"] = "no-referrer"
        response["X-Content-Type-Options"] = "nosniff"
        response["X-Frame-Options"] = "DENY"
        response["Content-Security-Policy"] = "frame-ancestors 'none'; base-uri 'none'; object-src 'none'; form-action 'self'"
        if request.path.startswith("/api/"):
            response["Cache-Control"] = "no-store"
        return response


def endpoint(methods, protected=True):
    def decorate(view):
        @wraps(view)
        def handle(request, *args, **kwargs):
            try:
                if request.method not in methods.split():
                    raise APIError("Method not allowed.", 405)
                if request.method in ("POST", "PATCH"):
                    if request.headers.get("Sec-Fetch-Site") == "cross-site":
                        raise APIError("Cross-site requests are blocked.", 403)
                    origin = request.headers.get("Origin")
                    local = settings.DEMO and origin == request.build_absolute_uri("/").rstrip("/")
                    if origin and origin != settings.TRACKER_ORIGIN and not local:
                        raise APIError("Unrecognized browser origin.", 403)
                    if request.body and request.content_type != "application/json":
                        raise APIError("Send a JSON request.", 415)
                    try:
                        request.data = json.loads(request.body) if request.body else {}
                    except (ValueError, UnicodeError):
                        raise APIError("Enter valid JSON.")
                    if not isinstance(request.data, dict):
                        raise APIError("Enter a JSON object.")
                request.uid, request.worker = viewer(request) if protected else (None, None)
                return view(request, *args, **kwargs)
            except APIError as exc:
                return JsonResponse({"error": exc.message}, status=exc.status)
        return handle
    return decorate


def permission(condition, message="You do not have access to this action."):
    if not condition:
        raise APIError(message, 403)


def text(data, key, label, maximum):
    value = data.get(key)
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= maximum:
        raise APIError(f"Enter a valid {label}.")
    return value.strip()


def calendar_date(data, key):
    try:
        return date.fromisoformat(data.get(key, ""))
    except (ValueError, TypeError):
        raise APIError("Enter a valid date.")


def integer(data, key, lower, upper):
    try:
        value = int(str(data.get(key, "")))
        if lower <= value <= upper:
            return value
    except ValueError:
        pass
    raise APIError(f"Enter {key.replace('_', ' ')} between {lower} and {upper}.")


def record(query, message):
    row = query.first()
    if row is None:
        raise APIError(message, 404)
    return row


def scoped(request):
    if request.worker:
        return Child.objects.filter(workers=request.worker)
    owned = Q(guardian_id=request.uid)
    if request.account.account_type != DemoAccount.AccountType.GUARDIAN:
        return Child.objects.filter(owned)
    shared = GuardianShare.objects.filter(guardian_id=request.uid, accepted=True).values_list("child_id", flat=True)
    return Child.objects.filter(owned | Q(pk__in=list(shared)))


def patient(request, child_id):
    return record(scoped(request).filter(pk=child_id), "Profile not found.")


def profile_json(child):
    return {"id": public_id(child.pk), "name": child.name, "birth_date": child.birth_date,
            "sector": child.sector, "guardian_id": str(child.guardian_id)}


@endpoint("GET POST PATCH")
def guardian_shares(request, child_id=None):
    if request.method == "POST":
        permission(not request.worker and not request.account.administrator)
        child = record(Child.objects.filter(pk=child_id, guardian_id=request.uid), "Profile not found.")
        try:
            recipient = str(UUID(request.data.get("guardian_id", "")))
        except (ValueError, AttributeError, TypeError):
            raise APIError("Enter a valid guardian account ID.") from None
        permission(recipient != str(request.uid), "Choose another guardian account.")
        record(DemoAccount.objects.filter(uuid=recipient, confirmed=True, account_type=DemoAccount.AccountType.GUARDIAN),
               "Confirmed guardian account not found.")
        try:
            with transaction.atomic():
                GuardianShare.objects.create(child=child, guardian_id=recipient)
        except IntegrityError:
            raise APIError("This guardian already has an invitation or access.", 409) from None
        return JsonResponse({"message": "Invitation sent to the guardian dashboard."}, status=201)

    if request.method == "PATCH":
        share_id = record_id(request.data.get("share_id"))
        shares = GuardianShare.objects.filter(pk=share_id)
        action = request.data.get("action")
        if action in ("accept", "decline"):
            permission(request.account.account_type == DemoAccount.AccountType.GUARDIAN)
            incoming = shares.filter(guardian_id=request.uid, accepted=False)
            changed = incoming.update(accepted=True) if action == "accept" else incoming.delete()[0]
        elif action == "revoke":
            owned = list(Child.objects.filter(guardian_id=request.uid).values_list("pk", flat=True))
            changed = shares.filter(child_id__in=owned).delete()[0]
        else:
            raise APIError("Choose a valid sharing action.")
        if not changed:
            raise APIError("Invitation or access not found.", 404)
        return JsonResponse({"message": "Guardian access updated."})

    if child_id is not None:
        child = record(Child.objects.filter(pk=child_id, guardian_id=request.uid), "Profile not found.")
        rows = GuardianShare.objects.filter(child=child)
    else:
        permission(request.account.account_type == DemoAccount.AccountType.GUARDIAN)
        rows = GuardianShare.objects.filter(guardian_id=request.uid)
    return JsonResponse({"items": [
        {"id": public_id(row.pk), "profile_id": public_id(row.child_id), "name": row.child.name,
         "guardian_id": str(row.guardian_id), "accepted": row.accepted}
        for row in rows.select_related("child").order_by("pk")
    ]})


def dose_status(dose, today):
    if dose.given_date:
        return "completed"
    if dose.due_date < today:
        return "overdue"
    return "due" if dose.due_date <= today + timedelta(days=7) else "upcoming"


def doses_for(child):
    return child.doses.filter(Q(schedule__active=True) | Q(given_date__isnull=False))


def dose_json(dose, today, history=False):
    result = {"id": public_id(dose.pk), "vaccine": dose.schedule.vaccine.name, "number": dose.schedule.number,
              "due_date": dose.due_date, "given_date": dose.given_date, "status": dose_status(dose, today),
              "worker": dose.worker.label if dose.worker else None}
    if history:
        result["corrections"] = [
            {"previous": row.previous_date, "revised": row.revised_date, "reason": row.reason,
             "worker": row.worker.label, "recorded_at": row.recorded_at}
            for row in dose.corrections.all().order_by("recorded_at", "id")
        ]
    return result


def appointment_json(row):
    status = "rescheduled" if row.rescheduled and row.status == "scheduled" else row.status
    return {"id": public_id(row.pk), "starts_at": row.starts_at, "status": status, "worker": row.worker.label,
            "clinic": row.clinic, "vaccine": row.dose.schedule.vaccine.name if row.dose else None,
            "number": row.dose.schedule.number if row.dose else None}


def add_schedules(child):
    for schedule in Schedule.objects.filter(active=True):
        ensure_dose(child, schedule)


def ensure_dose(child, schedule):
    Dose.objects.get_or_create(child=child, schedule=schedule, defaults={
        "due_date": child.birth_date + timedelta(days=schedule.offset_days),
    })


@endpoint("GET", False)
def config(request):
    return JsonResponse({"demo": settings.DEMO})


@endpoint("POST", False)
def auth(request, action):
    if action not in ("signup", "login", "confirm", "resend", "forgot", "reset"):
        raise APIError("Account action not found.", 404)
    return JsonResponse(authenticate(action, request.data))


@endpoint("GET PATCH")
def me(request):
    worker = request.worker
    account = request.account
    if request.method == "PATCH":
        if request.data.get("request_provider") is True:
            account.provider_requested = True
            account.save(update_fields=["provider_requested"])
        elif type(request.data.get("email_reminders")) is bool:
            account.email_reminders = request.data["email_reminders"]
            account.save(update_fields=["email_reminders"])
        else:
            raise APIError("Choose an account setting.")
    return JsonResponse({"id": str(request.uid),
                         "account_type": account.account_type,
                         "role": "administrator" if account.administrator else "health worker" if worker else "patient or guardian",
                         "worker": bool(worker), "administrator": account.administrator,
                         "provider_requested": account.provider_requested, "email_reminders": account.email_reminders,
                         "catalog_admin": bool(worker and worker.manage_catalog)})


@endpoint("GET PATCH")
def provider_access(request):
    permission(request.account.administrator)
    if request.method == "PATCH":
        try:
            uid = UUID(request.data.get("user_id", ""))
        except (ValueError, TypeError, AttributeError):
            raise APIError("Enter a valid account ID.") from None
        account = record(DemoAccount.objects.filter(uuid=uid, confirmed=True, provider_requested=True),
                         "Provider request not found.")
        action = request.data.get("action")
        if action == "approve":
            label = text(request.data, "label", "provider name", 100)
            Worker.objects.update_or_create(user_id=uid, defaults={"label": label, "active": True,
                                             "manage_catalog": request.data.get("catalog") is True})
        elif action == "revoke":
            Worker.objects.filter(pk=uid).update(active=False)
        elif action in ("assign", "unassign"):
            worker = record(Worker.objects.filter(pk=uid, active=True), "Approved provider not found.")
            child_id = record_id(request.data.get("profile_id", ""))
            child = record(Child.objects.filter(pk=child_id), "Profile not found.")
            if action == "assign":
                child.workers.add(worker)
            else:
                child.workers.remove(worker)
        else:
            raise APIError("Choose a valid access action.")
    accounts = list(DemoAccount.objects.filter(confirmed=True, provider_requested=True).order_by("email"))
    approved = Worker.objects.filter(pk__in=[account.uuid for account in accounts], active=True)
    workers = {worker.pk: worker for worker in approved}
    return JsonResponse({"items": [{"id": str(account.uuid), "email": account.email,
                         "approved": account.uuid in workers} for account in accounts]})


def record_id(value):
    import re

    if not re.fullmatch(RecordId.regex, str(value)):
        raise APIError("Enter a valid record ID.")
    return RecordId().to_python(str(value))


@endpoint("GET POST")
def profiles(request):
    if request.method == "GET":
        query = scoped(request)
        needle = request.GET.get("q", "").strip()[:100]
        selected = request.GET.get("status", "")
        today = localdate()
        if selected:
            active = Q(doses__schedule__active=True, doses__given_date__isnull=True)
            conditions = {"overdue": active & Q(doses__due_date__lt=today),
                          "due": active & Q(doses__due_date__range=(today, today + timedelta(days=7))),
                          "upcoming": active & Q(doses__due_date__gt=today + timedelta(days=7)),
                          "completed": Q(doses__given_date__isnull=False)}
            if selected not in conditions:
                raise APIError("Choose a valid dose status.")
            query = query.filter(conditions[selected]).distinct()
        if needle:
            query = query.filter(Q(name__icontains=needle) | Q(sector__icontains=needle))
        page = integer({"page": request.GET.get("page", "1")}, "page", 1, 100000)
        offset = (page - 1) * 10
        rows = list(query.order_by("name", "id")[offset:offset + 11])
        reminders = Dose.objects.filter(child__in=scoped(request), schedule__active=True,
                                        given_date__isnull=True, due_date__lte=today + timedelta(days=7))
        return JsonResponse({"items": [profile_json(row) for row in rows[:10]],
                             "next": page + 1 if len(rows) > 10 else None,
                             "reminders": {"overdue": reminders.filter(due_date__lt=today).count(),
                                           "due": reminders.filter(due_date=today).count(),
                                           "soon": reminders.filter(due_date__gt=today).count()}})
    data = request.data
    name = text(data, "name", "profile name", 100)
    sector = text(data, "sector", "sector", 80)
    birth = calendar_date(data, "birth_date")
    if not date(1900, 1, 1) <= birth <= localdate():
        raise APIError("Enter a birth date from 1900 through today.")
    owner = request.uid
    if request.worker:
        try:
            owner = UUID(data.get("guardian_id", ""))
        except (ValueError, AttributeError, TypeError):
            raise APIError("Enter the patient or guardian account ID.")
    with transaction.atomic():
        child = Child.objects.create(name=name, sector=sector, birth_date=birth, guardian_id=owner)
        if request.worker:
            child.workers.add(request.worker)
        add_schedules(child)
    return JsonResponse(profile_json(child), status=201)


@endpoint("GET PATCH")
def detail(request, child_id):
    child = patient(request, child_id)
    if request.method == "PATCH":
        permission(request.worker or str(child.guardian_id) == str(request.uid))
        modified = ["name", "sector"]
        with transaction.atomic():
            child = patient(request, child_id)
            child.name = text(request.data, "name", "profile name", 100)
            child.sector = text(request.data, "sector", "sector", 80)
            if "birth_date" in request.data:
                birth = calendar_date(request.data, "birth_date")
                if not date(1900, 1, 1) <= birth <= localdate():
                    raise APIError("Enter a birth date from 1900 through today.")
                if birth != child.birth_date:
                    if child.doses.filter(given_date__isnull=False).exists():
                        raise APIError("Birth date changes require administrator review after a dose is recorded.")
                    child.birth_date = birth
                    modified.append("birth_date")
                    doses = list(child.doses.select_related("schedule"))
                    for dose in doses:
                        dose.due_date = birth + timedelta(days=dose.schedule.offset_days)
                    Dose.objects.bulk_update(doses, ["due_date"])
            child.save(update_fields=modified)
    rows = doses_for(child).select_related("schedule__vaccine", "worker").order_by("due_date", "schedule__number", "id")
    today = localdate()
    return JsonResponse({"profile": profile_json(child),
                         "doses": [dose_json(row, today, history=bool(request.worker)) for row in rows],
                         "appointments": [appointment_json(row) for row in child.appointments.select_related("worker").order_by("starts_at", "id")]})


@endpoint("PATCH")
def administer(request, child_id, dose_id):
    permission(request.worker)
    child = patient(request, child_id)
    given = calendar_date(request.data, "given_date")
    if given > localdate():
        raise APIError("Enter an administration date through today.")
    with transaction.atomic():
        child = patient(request, child_id)
        if given < child.birth_date:
            raise APIError("Enter an administration date on or after the birth date.")
        dose = record(doses_for(child).filter(pk=dose_id).select_related("schedule__vaccine", "worker"), "Dose not found.")
        if request.data.get("action") == "correct":
            if not dose.given_date:
                raise APIError("Record this dose before correcting it.")
            reason = text(request.data, "reason", "correction reason", 250)
            if dose.given_date == given:
                raise APIError("Enter a different administration date.")
            Correction.objects.create(dose=dose, worker=request.worker, previous_date=dose.given_date,
                                      revised_date=given, reason=reason)
            Dose.objects.filter(pk=dose.pk).update(given_date=given)
        else:
            updated = Dose.objects.filter(pk=dose.pk, given_date__isnull=True).update(given_date=given, worker=request.worker)
            if not updated:
                raise APIError("This dose has already been recorded.")
        dose.refresh_from_db()
    return JsonResponse(dose_json(dose, localdate(), history=True))


def appointment_time(data):
    try:
        value = datetime.fromisoformat(data.get("starts_at", ""))
        value = make_aware(value) if is_naive(value) else value
        if value > now():
            return value
    except (ValueError, TypeError, OverflowError):
        pass
    raise APIError("Choose a future appointment date and time.")


@endpoint("POST")
def appointments(request, child_id):
    permission(request.worker)
    child = patient(request, child_id)
    dose_id = request.data.get("dose_id")
    dose = record(doses_for(child).filter(pk=record_id(dose_id), given_date__isnull=True),
                  "Pending dose not found.") if dose_id else None
    clinic = request.data.get("clinic", "")
    if not isinstance(clinic, str) or len(clinic) > 120:
        raise APIError("Enter a valid clinic name.")
    row = Appointment.objects.create(child=child, worker=request.worker, starts_at=appointment_time(request.data),
                                     dose=dose, clinic=clinic.strip())
    return JsonResponse(appointment_json(row), status=201)


@endpoint("PATCH")
def change_appointment(request, child_id, appointment_id):
    permission(request.worker)
    child = patient(request, child_id)
    with transaction.atomic():
        row = record(child.appointments.filter(pk=appointment_id), "Appointment not found.")
        if row.status != Appointment.Status.SCHEDULED:
            raise APIError("Only scheduled appointments can be changed.")
        action = request.data.get("action")
        if action == "reschedule":
            row.starts_at = appointment_time(request.data)
            row.rescheduled = True
            row.reminder_sent = False
        elif action == "attended":
            if row.starts_at > now():
                raise APIError("The appointment has not started.")
            row.status = Appointment.Status.ATTENDED
        elif action == "cancelled":
            row.status = Appointment.Status.CANCELLED
        else:
            raise APIError("Choose a valid appointment action.")
        row.save(update_fields=["starts_at", "status", "rescheduled", "reminder_sent"])
    return JsonResponse(appointment_json(row))


@endpoint("POST")
def remind(request, child_id, appointment_id):
    permission(request.worker)
    child = patient(request, child_id)
    visits = child.appointments.filter(pk=appointment_id, status=Appointment.Status.SCHEDULED, starts_at__gt=now())
    visit = record(visits, "Upcoming appointment not found.")
    account = record(DemoAccount.objects.filter(uuid=child.guardian_id, email_reminders=True, confirmed=True),
                     "The guardian has not enabled email reminders.")
    if not visits.filter(reminder_sent=False).update(reminder_sent=True):
        raise APIError("A reminder was already sent.")
    try:
        send_notice(account.email, "Vaccination Tracker reminder",
                    "You have an upcoming appointment. Sign in to view the details: " + settings.TRACKER_ORIGIN)
    except APIError:
        visits.filter(pk=visit.pk).update(reminder_sent=False)
        raise
    return JsonResponse({"message": "Reminder sent."})


@endpoint("GET")
def queue(request):
    today = localdate()
    filters = {
        "overdue": Q(given_date__isnull=True, due_date__lt=today),
        "due": Q(given_date__isnull=True, due_date__range=(today, today + timedelta(days=7))),
        "upcoming": Q(given_date__isnull=True, due_date__gt=today + timedelta(days=7)),
        "completed": Q(given_date__isnull=False),
    }
    status = request.GET.get("status", "")
    if status and status not in filters and status != "rescheduled":
        raise APIError("Choose a valid dose status.")
    page = integer({"page": request.GET.get("page", "1")}, "page", 1, 100000)
    needle = request.GET.get("q", "").strip()[:100]
    records = Dose.objects.filter(child__in=scoped(request)).filter(
        Q(schedule__active=True) | Q(given_date__isnull=False))
    visits = Appointment.objects.filter(child__in=scoped(request), status=Appointment.Status.SCHEDULED)
    if request.GET.get("upcoming") == "1":
        visits = visits.filter(starts_at__gte=now())
    if request.GET.get("profile"):
        profile = patient(request, record_id(request.GET["profile"]))
        records = records.filter(child=profile)
        visits = visits.filter(child=profile)
    for parameter, operator in (("from", "gte"), ("to", "lte")):
        if request.GET.get(parameter):
            boundary = calendar_date(request.GET, parameter)
            if boundary == date.max:
                raise APIError("Choose an earlier calendar date.")
            records = records.filter(**{"due_date__" + operator: boundary})
            visit_date = make_aware(datetime.combine(boundary + timedelta(days=operator == "lte"), datetime.min.time()))
            visits = visits.filter(**{"starts_at__" + ("lt" if operator == "lte" else "gte"): visit_date})
    counts = records.aggregate(**{key: Count("pk", filter=value) for key, value in filters.items()})
    if status == "rescheduled":
        records = records.none()
        visits = visits.filter(rescheduled=True)
    elif status:
        records = records.filter(filters[status])
    if needle:
        records = records.filter(Q(child__name__icontains=needle) | Q(schedule__vaccine__name__icontains=needle))
    start = (page - 1) * 15
    rows = list(records.select_related("child", "schedule__vaccine", "worker")
                .order_by("-due_date" if status == "completed" else "due_date", "pk")[start:start + 16])
    return JsonResponse({"counts": counts, "next": page + 1 if len(rows) > 15 else None,
                         "appointments": [{**appointment_json(visit), "profile_id": public_id(visit.child_id),
                                           "profile_name": visit.child.name}
                                          for visit in visits.select_related("child", "worker").order_by("starts_at")[:100]],
                         "items": [{**dose_json(dose, today), "profile_id": public_id(dose.child_id),
                                    "profile_name": dose.child.name} for dose in rows[:15]]})


@endpoint("GET")
def analytics(request):
    permission(request.worker)
    rows = (Dose.objects.filter(child__in=scoped(request), given_date__isnull=True,
                                due_date__lt=localdate(), schedule__active=True)
            .values("child__sector").annotate(count=Count("id")).order_by("-count", "child__sector"))
    return JsonResponse({"items": [{"sector": row["child__sector"], "count": row["count"]} for row in rows]})


@endpoint("GET POST")
def catalog(request):
    permission(request.worker)
    if request.method == "POST":
        permission(request.worker.manage_catalog, "Catalog permission is required.")
        label = text(request.data, "name", "vaccine name", 100)
        number = integer(request.data, "number", 1, 30)
        offset = integer(request.data, "offset_days", 0, 36500)
        with transaction.atomic():
            vaccine, _ = Vaccine.objects.get_or_create(name=label)
            source, version = schedule_provenance(request.data)
            schedule, created = Schedule.objects.get_or_create(vaccine=vaccine, number=number,
                defaults={"offset_days": offset, "source": source, "version": version})
            if not created:
                raise APIError("This vaccine and dose number already exist.")
            for child in Child.objects.only("id", "birth_date").iterator():
                ensure_dose(child, schedule)
    rows = Schedule.objects.select_related("vaccine").order_by("vaccine__name", "number")
    return JsonResponse({"items": [schedule_json(row) for row in rows]}, status=201 if request.method == "POST" else 200)


def schedule_json(row):
    return {"id": public_id(row.pk), "name": row.vaccine.name, "number": row.number, "offset_days": row.offset_days,
            "active": row.active, "source": row.source, "version": row.version}


def schedule_provenance(data):
    source, version = data.get("source", ""), data.get("version", "")
    if not isinstance(source, str) or not isinstance(version, str):
        raise APIError("Enter a valid schedule source and version.")
    source, version = source.strip(), version.strip()
    if bool(source) != bool(version) or len(source) > 250 or len(version) > 80:
        raise APIError("Provide both the source and version for an imported schedule.")
    return source, version


@endpoint("PATCH")
def edit_schedule(request, schedule_id):
    permission(request.worker and request.worker.manage_catalog, "Catalog permission is required.")
    active = request.data.get("active")
    offset = integer(request.data, "offset_days", 0, 36500)
    if type(active) is not bool:
        raise APIError("Choose whether this schedule is active.")
    with transaction.atomic():
        row = record(Schedule.objects.filter(pk=schedule_id), "Schedule not found.")
        row.active, row.offset_days = active, offset
        if "source" in request.data or "version" in request.data:
            row.source, row.version = schedule_provenance(request.data)
        row.save(update_fields=["active", "offset_days", "source", "version"])
        if active:
            for child in Child.objects.only("id", "birth_date").iterator():
                ensure_dose(child, row)
        pending = list(Dose.objects.filter(schedule=row, given_date__isnull=True).select_related("child"))
        for dose in pending:
            dose.due_date = dose.child.birth_date + timedelta(days=offset)
        Dose.objects.bulk_update(pending, ["due_date"])
    return JsonResponse(schedule_json(row))


def shell(request):
    return FileResponse((settings.BASE_DIR / "web" / "index.html").open("rb"), content_type="text/html; charset=utf-8")


def asset(request, filename):
    if filename not in ("tracker.js", "tracker.css", "favicon.svg"):
        raise Http404
    return FileResponse((settings.BASE_DIR / "web" / filename).open("rb"))
