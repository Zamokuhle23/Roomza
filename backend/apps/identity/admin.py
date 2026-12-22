from django.contrib import admin

from .models import IdentityAuditLog, RegistrationSession


class IdentityAuditLogInline(admin.TabularInline):
    model = IdentityAuditLog
    extra = 0
    readonly_fields = ("action", "message", "payload", "created_at")


@admin.register(RegistrationSession)
class RegistrationSessionAdmin(admin.ModelAdmin):
    list_display = ("whatsapp_number", "full_name", "status", "provider", "provider_reference", "created_at", "completed_at")
    list_filter = ("status", "provider")
    search_fields = ("whatsapp_number", "full_name", "email", "provider_reference")
    readonly_fields = [f.name for f in RegistrationSession._meta.fields]
    inlines = [IdentityAuditLogInline]


@admin.register(IdentityAuditLog)
class IdentityAuditLogAdmin(admin.ModelAdmin):
    list_display = ("created_at", "action", "session")
    list_filter = ("action",)
    search_fields = ("action", "message")
