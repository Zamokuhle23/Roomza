from django.core.management.base import BaseCommand

from apps.rentals.payments import poll_pending_rental_transactions


class Command(BaseCommand):
    help = "Poll active rental MoMo payment requests for reconciliation and expire overdue requests."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=100)

    def handle(self, *args, **options):
        result = poll_pending_rental_transactions(limit=options["limit"])
        self.stdout.write(
            self.style.SUCCESS(
                f"Checked {result['checked']} pending rental payment(s); expired {result['expired']}; errors {result['errors']}."
            )
        )
