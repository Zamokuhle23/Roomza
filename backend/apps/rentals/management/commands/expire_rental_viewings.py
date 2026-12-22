from django.core.management.base import BaseCommand

from apps.rentals.services import expire_overdue_viewing_requests


class Command(BaseCommand):
    help = "Expire rental viewing requests whose five-minute landlord response deadline has passed."

    def handle(self, *args, **options):
        count = expire_overdue_viewing_requests()
        self.stdout.write(self.style.SUCCESS(f"Expired {count} overdue rental viewing request(s)."))
