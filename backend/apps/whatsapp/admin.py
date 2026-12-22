from django.contrib import admin

from .models import SupportEscalation, WhatsAppConversation, WhatsAppMessage


@admin.register(WhatsAppConversation)
class WhatsAppConversationAdmin(admin.ModelAdmin):
    list_display = ("phone_number", "profile_name", "customer", "human_takeover", "last_message_at", "expires_at")
    list_filter = ("human_takeover",)
    search_fields = ("phone_number", "profile_name", "customer__full_name")
    readonly_fields = ("created_at", "updated_at")


@admin.register(WhatsAppMessage)
class WhatsAppMessageAdmin(admin.ModelAdmin):
    list_display = ("conversation", "direction", "message_type", "status", "created_at")
    list_filter = ("direction", "status", "message_type")
    search_fields = ("conversation__phone_number", "body", "wa_message_id")
    readonly_fields = ("created_at", "updated_at")


@admin.register(SupportEscalation)
class SupportEscalationAdmin(admin.ModelAdmin):
    list_display = ("id", "conversation", "reason", "status", "assigned_admin", "created_at")
    list_filter = ("status",)
    search_fields = ("reason", "details", "conversation__phone_number", "booking_reference")
    readonly_fields = ("created_at", "updated_at", "resolved_at")
