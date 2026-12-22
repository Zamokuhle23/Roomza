from django.contrib import admin

from .models import PaymentLog, PaymentTransaction


class PaymentLogInline(admin.TabularInline):
    model = PaymentLog
    extra = 0
    readonly_fields = ("level", "event", "message", "payload", "created_at")


@admin.register(PaymentTransaction)
class PaymentTransactionAdmin(admin.ModelAdmin):
    list_display = (
        "reference",
        "booking",
        "status",
        "amount",
        "currency",
        "phone",
        "flagged_for_review",
        "created_at",
    )
    list_filter = ("status", "provider", "currency", "flagged_for_review")
    search_fields = ("reference", "momo_reference_id", "momo_financial_transaction_id", "phone", "booking__reference")
    readonly_fields = [f.name for f in PaymentTransaction._meta.fields]
    inlines = [PaymentLogInline]


@admin.register(PaymentLog)
class PaymentLogAdmin(admin.ModelAdmin):
    list_display = ("created_at", "level", "event", "transaction", "booking")
    list_filter = ("level", "event")
    search_fields = ("event", "message", "transaction__reference", "booking__reference")
