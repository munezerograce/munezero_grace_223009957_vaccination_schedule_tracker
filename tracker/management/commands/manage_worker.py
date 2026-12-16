from uuid import UUID

from django.core.management.base import BaseCommand, CommandError
from django.core.exceptions import ValidationError

from tracker.database import transaction
from tracker.models import Child, Worker


class Command(BaseCommand):
    help = "Trusted operator access: grant, assign or unassign a verified Supabase user."

    def add_arguments(self, parser):
        parser.add_argument("action", choices=("grant", "assign", "unassign"))
        parser.add_argument("user_id", type=UUID)
        parser.add_argument("--label")
        parser.add_argument("--profile")
        parser.add_argument("--catalog", action="store_true")

    @transaction.atomic
    def handle(self, *args, **options):
        uid = options["user_id"]
        action = options["action"]
        if action == "grant":
            label = (options["label"] or "").strip()
            if not 1 <= len(label) <= 100:
                raise CommandError("Supply the approved display label with --label.")
            Worker.objects.update_or_create(user_id=uid, defaults={"label": label, "manage_catalog": options["catalog"]})
            self.stdout.write("Worker role saved.")
            return
        worker = Worker.objects.filter(pk=uid).first()
        try:
            child = Child.objects.filter(pk=options["profile"]).first()
        except (ValidationError, ValueError):
            raise CommandError("Enter a valid profile ID.") from None
        if not worker or not child:
            raise CommandError("Worker or profile not found.")
        if action == "assign":
            child.workers.add(worker)
        else:
            child.workers.remove(worker)
        self.stdout.write("Assignment updated.")
