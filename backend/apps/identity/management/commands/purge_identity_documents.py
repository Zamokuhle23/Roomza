from django.core.management.base import BaseCommand

from apps.identity.services import purge_expired_documents


class Command(BaseCommand):
    help = "Securely delete identity documents past the configured retention period."

    def handle(self, *args, **options):
        count = purge_expired_documents()
        self.stdout.write(self.style.SUCCESS(f"Purged identity documents for {count} registration session(s)."))
