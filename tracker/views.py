import json
from datetime import date, datetime, timedelta
from functools import wraps
from uuid import UUID

from django.conf import settings
from django.db import connection, transaction
from django.db.models import Count, Q
from django.http import FileResponse, Http404, JsonResponse
from django.utils.timezone import is_naive, localdate, make_aware, now

from .auth import APIError, authenticate, viewer
from .models import Appointment, Child, Correction, Dose, Schedule, Vaccine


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
                    local = settings.DEMO and origin in ("http://127.0.0.1:8000", "http://localhost:8000")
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
    return Child.objects.filter(guardian_id=request.uid)


def patient(request, child_id):
    return record(scoped(request).filter(pk=child_id), "Profile not found.")


def profile_json(child):
    return {"id": child.pk, "name": child.name, "birth_date": child.birth_date,
            "sector": child.sector, "guardian_id": str(child.guardian_id)}


def dose_status(dose, today):
    if dose.given_date:
        return "completed"
    if dose.due_date < today:
        return "overdue"
    return "due" if dose.due_date == today else "upcoming"


def doses_for(child):
    return child.doses.filter(Q(schedule__active=True) | Q(given_date__isnull=False))


def dose_json(dose, today, history=False):
    result = {"id": dose.pk, "vaccine": dose.schedule.vaccine.name, "number": dose.schedule.number,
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
    return {"id": row.pk, "starts_at": row.starts_at, "status": row.status, "worker": row.worker.label}


def add_schedules(child):
    Dose.objects.bulk_create(
        [Dose(child=child, schedule=schedule, due_date=child.birth_date + timedelta(days=schedule.offset_days))
         for schedule in Schedule.objects.filter(active=True)], ignore_conflicts=True,
    )


def lock_schedule_writes():
    # SQLite starts IMMEDIATE transactions. On PostgreSQL use a matching
    # transaction-scoped lock so schedule edits cannot race profile creation.
    if connection.vendor == "postgresql":
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(%s)", [913013])


@endpoint("GET", False)
def config(request):
    return JsonResponse({"demo": settings.DEMO})


@endpoint("POST", False)
def auth(request, action):
    if action not in ("signup", "login", "confirm", "resend"):
        raise APIError("Account action not found.", 404)
    return JsonResponse(authenticate(action, request.data))


@endpoint("GET")
def me(request):
    worker = request.worker
    return JsonResponse({"id": str(request.uid), "role": "health worker" if worker else "patient or guardian",
                         "worker": bool(worker), "catalog_admin": bool(worker and worker.manage_catalog)})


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
                          "due": active & Q(doses__due_date=today),
                          "upcoming": active & Q(doses__due_date__gt=today),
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
        lock_schedule_writes()
        child = Child.objects.create(name=name, sector=sector, birth_date=birth, guardian_id=owner)
        if request.worker:
            child.workers.add(request.worker)
        add_schedules(child)
    return JsonResponse(profile_json(child), status=201)


@endpoint("GET PATCH")
def detail(request, child_id):
    child = patient(request, child_id)
    if request.method == "PATCH":
        modified = ["name", "sector"]
        with transaction.atomic():
            lock_schedule_writes()
            child = record(scoped(request).filter(pk=child_id).select_for_update(of=("self",)), "Profile not found.")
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
    rows = (doses_for(child).select_related("schedule__vaccine", "worker")
            .prefetch_related("corrections__worker").order_by("due_date", "schedule__number", "id"))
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
        lock_schedule_writes()
        child = record(scoped(request).filter(pk=child.pk).select_for_update(of=("self",)), "Profile not found.")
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
    row = Appointment.objects.create(child=child, worker=request.worker, starts_at=appointment_time(request.data))
    return JsonResponse(appointment_json(row), status=201)


@endpoint("PATCH")
def change_appointment(request, child_id, appointment_id):
    permission(request.worker)
    child = patient(request, child_id)
    with transaction.atomic():
        row = record(child.appointments.select_for_update().filter(pk=appointment_id), "Appointment not found.")
        if row.status != Appointment.Status.SCHEDULED:
            raise APIError("Only scheduled appointments can be changed.")
        action = request.data.get("action")
        if action == "reschedule":
            row.starts_at = appointment_time(request.data)
        elif action == "attended":
            if row.starts_at > now():
                raise APIError("The appointment has not started.")
            row.status = Appointment.Status.ATTENDED
        elif action == "cancelled":
            row.status = Appointment.Status.CANCELLED
        else:
            raise APIError("Choose a valid appointment action.")
        row.save(update_fields=["starts_at", "status"])
    return JsonResponse(appointment_json(row))


@endpoint("GET")
def queue(request):
    today = localdate()
    filters = {
        "overdue": Q(given_date__isnull=True, due_date__lt=today),
        "due": Q(given_date__isnull=True, due_date=today),
        "upcoming": Q(given_date__isnull=True, due_date__gt=today),
        "completed": Q(given_date__isnull=False),
    }
    status = request.GET.get("status", "")
    if status and status not in filters:
        raise APIError("Choose a valid dose status.")
    page = integer({"page": request.GET.get("page", "1")}, "page", 1, 100000)
    needle = request.GET.get("q", "").strip()[:100]
    records = Dose.objects.filter(child__in=scoped(request)).filter(
        Q(schedule__active=True) | Q(given_date__isnull=False))
    counts = records.aggregate(**{key: Count("pk", filter=value) for key, value in filters.items()})
    if status:
        records = records.filter(filters[status])
    if needle:
        records = records.filter(Q(child__name__icontains=needle) | Q(schedule__vaccine__name__icontains=needle))
    start = (page - 1) * 15
    rows = list(records.select_related("child", "schedule__vaccine", "worker")
                .order_by("-due_date" if status == "completed" else "due_date", "pk")[start:start + 16])
    return JsonResponse({"counts": counts, "next": page + 1 if len(rows) > 15 else None,
                         "items": [{**dose_json(dose, today), "profile_id": dose.child_id,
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
            lock_schedule_writes()
            vaccine, _ = Vaccine.objects.get_or_create(name=label)
            schedule, created = Schedule.objects.get_or_create(vaccine=vaccine, number=number, defaults={"offset_days": offset})
            if not created:
                raise APIError("This vaccine and dose number already exist.")
            Dose.objects.bulk_create(
                (Dose(child=child, schedule=schedule, due_date=child.birth_date + timedelta(days=offset))
                 for child in Child.objects.only("id", "birth_date").iterator()), ignore_conflicts=True,
            )
    rows = Schedule.objects.select_related("vaccine").order_by("vaccine__name", "number")
    return JsonResponse({"items": [schedule_json(row) for row in rows]}, status=201 if request.method == "POST" else 200)


def schedule_json(row):
    return {"id": row.pk, "name": row.vaccine.name, "number": row.number, "offset_days": row.offset_days, "active": row.active}


@endpoint("PATCH")
def edit_schedule(request, schedule_id):
    permission(request.worker and request.worker.manage_catalog, "Catalog permission is required.")
    active = request.data.get("active")
    offset = integer(request.data, "offset_days", 0, 36500)
    if type(active) is not bool:
        raise APIError("Choose whether this schedule is active.")
    with transaction.atomic():
        lock_schedule_writes()
        row = record(Schedule.objects.select_for_update().filter(pk=schedule_id), "Schedule not found.")
        row.active, row.offset_days = active, offset
        row.save(update_fields=["active", "offset_days"])
        if active:
            Dose.objects.bulk_create(
                (Dose(child=child, schedule=row, due_date=child.birth_date + timedelta(days=offset))
                 for child in Child.objects.only("id", "birth_date").iterator()), ignore_conflicts=True,
            )
        pending = list(Dose.objects.filter(schedule=row, given_date__isnull=True).select_related("child"))
        for dose in pending:
            dose.due_date = dose.child.birth_date + timedelta(days=offset)
        Dose.objects.bulk_update(pending, ["due_date"])
    return JsonResponse(schedule_json(row))


def shell(request):
    base = settings.BASE_DIR
    route = request.path.strip("/")
    exported = base / "frontend" / "out" / (f"{route}.html" if route else "index.html")
    if not settings.DEMO and not exported.is_file():
        raise Http404("Frontend build missing.")
    source = exported if exported.is_file() else base / "web" / "index.html"
    return FileResponse(source.open("rb"), content_type="text/html; charset=utf-8")


def asset(request, filename):
    if filename not in ("tracker.js", "tracker.css"):
        raise Http404
    return FileResponse((settings.BASE_DIR / "web" / filename).open("rb"))


def next_asset(request, filename):
    root = (settings.BASE_DIR / "frontend" / "out" / "_next" / "static").resolve()
    target = (root / filename).resolve()
    if not target.is_relative_to(root) or not target.is_file():
        raise Http404
    return FileResponse(target.open("rb"))
