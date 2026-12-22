from django.core.management.base import BaseCommand

from apps.payments.services import expire_overdue_payments


class Command(BaseCommand):
    help = "Expire overdue temporary booking holds and their pending MTN MoMo payment transactions."

    def handle(self, *args, **options):
        expired = expire_overdue_payments()
        self.stdout.write(self.style.SUCCESS(f"Expired {expired} overdue payment transaction(s)."))
