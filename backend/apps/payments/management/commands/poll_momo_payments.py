from django.core.management.base import BaseCommand

from apps.payments.services import expire_overdue_payments, process_pending_payments


class Command(BaseCommand):
    help = (
        "Poll MTN MoMo for pending payment transactions (fallback when callbacks are missed) "
        "and expire reservations whose payment window has elapsed."
    )

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=100, help="Maximum number of transactions to check.")

    def handle(self, *args, **options):
        limit = max(int(options.get("limit") or 100), 1)
        result = process_pending_payments(limit=limit)
        self.stdout.write(
            self.style.SUCCESS(
                f"MTN MoMo polling complete: checked={result['checked']} expired={result['expired']}"
            )
        )
