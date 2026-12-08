import time

from django.core.management.base import BaseCommand

from scoring.jobs import run_due_jobs


class Command(BaseCommand):
    help = "Deliver webhooks and retry scoring that missed the request budget."

    def handle(self, *args, **options):
        self.stdout.write("worker listening")
        while True:
            worked = run_due_jobs()
            if not worked:
                time.sleep(0.25)
