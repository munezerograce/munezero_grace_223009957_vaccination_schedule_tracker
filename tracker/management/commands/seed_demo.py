from datetime import timedelta

from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils.timezone import localdate, now

from tracker.auth import DEMO_ADMIN, DEMO_GUARDIAN, DEMO_WORKER
from tracker.models import Appointment, Child, Dose, Schedule, Vaccine, Worker
from tracker.models import DemoAccount
from tracker.views import add_schedules


class Command(BaseCommand):
    help = "Create fictional classroom users, profiles and practice schedules."

    @transaction.atomic
    def handle(self, *args, **options):
        if not settings.DEMO:
            raise CommandError("The seed is only available in the SQLite demo.")
        for account, uid in (("guardian@demo.example", DEMO_GUARDIAN), ("worker@demo.example", DEMO_WORKER),
                             ("admin@demo.example", DEMO_ADMIN)):
            DemoAccount.objects.get_or_create(email=account, defaults={
                "uuid": uid, "confirmed": True, "password": make_password("Classroom13!"),
                "administrator": uid == DEMO_ADMIN, "provider_requested": uid == DEMO_WORKER,
            })
        worker, _ = Worker.objects.get_or_create(user_id=DEMO_WORKER, defaults={
            "label": "Demo Health Worker", "manage_catalog": True,
        })
        vaccine, _ = Vaccine.objects.get_or_create(name="Practice Vaccine A")
        for number, offset in enumerate((0, 30, 90), 1):
            Schedule.objects.get_or_create(vaccine=vaccine, number=number, defaults={"offset_days": offset})
        today = localdate()
        for index in range(1, 11):
            child, _ = Child.objects.get_or_create(name=f"Demo Profile {index:02}", guardian_id=DEMO_GUARDIAN,
                defaults={"birth_date": today - timedelta(days=index * 10),
                          "sector": "Demo North" if index % 2 else "Demo South"})
            child.workers.add(worker)
            add_schedules(child)
            if index == 1:
                Dose.objects.filter(child=child, schedule__number=1, schedule__vaccine=vaccine,
                                    given_date__isnull=True).update(given_date=child.birth_date, worker=worker)
                Appointment.objects.get_or_create(child=child, worker=worker,
                    defaults={"starts_at": now() + timedelta(days=2)})
        self.stdout.write("Three demo accounts and ten fictional profiles are ready.")
