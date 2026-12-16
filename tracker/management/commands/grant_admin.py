from django.core.management.base import BaseCommand, CommandError

from tracker.models import DemoAccount


class Command(BaseCommand):
    help = "Grant administrator access to an existing, confirmed tracker account."

    def add_arguments(self, parser):
        parser.add_argument("email")

    def handle(self, *args, **options):
        if not DemoAccount.objects.filter(email=options["email"].strip().lower(), confirmed=True).update(administrator=True):
            raise CommandError("Confirmed account not found.")
        self.stdout.write("Administrator access granted.")
