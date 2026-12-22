from django.core.management.base import BaseCommand
from django.db.models import Q

from apps.rentals import notifications
from apps.rentals.models import ViewingAppointment


class Command(BaseCommand):
    help = "Send due WhatsApp reminders for confirmed rental viewing appointments."

    def handle(self, *args, **options):
        from django.utils import timezone

        due = list(
            ViewingAppointment.objects.select_related(
                "viewing_request",
                "viewing_request__tenant",
                "viewing_request__rental_property",
                "viewing_request__rental_property__landlord",
                "viewing_request__rental_property__landlord__customer",
                "viewing_request__rental_property__location",
            ).filter(
                status=ViewingAppointment.STATUS_SCHEDULED,
                reminder_due_at__isnull=False,
                reminder_due_at__lte=timezone.now(),
            ).filter(
                Q(reminder_sent_at__isnull=True)
                | Q(tenant_reminder_sent_at__isnull=True)
                | Q(landlord_reminder_sent_at__isnull=True)
            )
        )
        sent = 0
        failed = 0
        for appointment in due:
            try:
                if notifications.notify_viewing_reminder(appointment):
                    sent += 1
                else:
                    failed += 1
            except Exception:
                failed += 1
                continue
        self.stdout.write(
            self.style.SUCCESS(
                f"Processed rental viewing reminders: sent={sent}, pending_retry={failed}."
            )
        )
