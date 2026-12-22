from rest_framework import serializers

from .models import SupportEscalation, WhatsAppConversation, WhatsAppMessage


class WhatsAppMessageSerializer(serializers.ModelSerializer):
    media_available = serializers.SerializerMethodField()

    class Meta:
        model = WhatsAppMessage
        fields = [
            "id",
            "conversation",
            "wa_message_id",
            "direction",
            "message_type",
            "body",
            "media_id",
            "media_mime_type",
            "media_available",
            "status",
            "error",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    def get_media_available(self, obj) -> bool:
        return bool(obj.media_file)


class WhatsAppConversationSerializer(serializers.ModelSerializer):
    customer_name = serializers.SerializerMethodField()
    assigned_admin_username = serializers.SerializerMethodField()
    last_message_body = serializers.SerializerMethodField()
    last_message_direction = serializers.SerializerMethodField()
    open_escalations_count = serializers.SerializerMethodField()
    is_expired = serializers.BooleanField(read_only=True)

    class Meta:
        model = WhatsAppConversation
        fields = [
            "id",
            "phone_number",
            "profile_name",
            "customer",
            "customer_name",
            "state",
            "last_message_at",
            "expires_at",
            "is_expired",
            "human_takeover",
            "takeover_at",
            "assigned_admin",
            "assigned_admin_username",
            "last_message_body",
            "last_message_direction",
            "open_escalations_count",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    def get_customer_name(self, obj) -> str:
        return obj.customer.full_name if obj.customer_id and obj.customer else ""

    def get_assigned_admin_username(self, obj) -> str:
        return obj.assigned_admin.username if obj.assigned_admin_id and obj.assigned_admin else ""

    def get_last_message_body(self, obj) -> str:
        annotated = getattr(obj, "last_message_body", None)
        if annotated is not None:
            return str(annotated)[:300]
        message = obj.messages.order_by("-created_at", "-id").only("body").first()
        return (message.body[:300] if message else "")

    def get_last_message_direction(self, obj) -> str:
        annotated = getattr(obj, "last_message_direction", None)
        if annotated is not None:
            return str(annotated)
        message = obj.messages.order_by("-created_at", "-id").only("direction").first()
        return message.direction if message else ""

    def get_open_escalations_count(self, obj) -> int:
        annotated = getattr(obj, "open_escalations_count", None)
        if annotated is not None:
            return int(annotated)
        return obj.escalations.filter(status__in=["OPEN", "IN_PROGRESS"]).count()


class SupportEscalationSerializer(serializers.ModelSerializer):
    conversation_phone = serializers.CharField(source="conversation.phone_number", read_only=True)
    conversation_profile_name = serializers.CharField(source="conversation.profile_name", read_only=True)
    customer_name = serializers.SerializerMethodField()
    assigned_admin_username = serializers.SerializerMethodField()

    class Meta:
        model = SupportEscalation
        fields = [
            "id",
            "conversation",
            "conversation_phone",
            "conversation_profile_name",
            "customer",
            "customer_name",
            "booking_reference",
            "reason",
            "details",
            "status",
            "assigned_admin",
            "assigned_admin_username",
            "resolution_note",
            "created_at",
            "updated_at",
            "resolved_at",
        ]
        read_only_fields = fields

    def get_customer_name(self, obj) -> str:
        return obj.customer.full_name if obj.customer_id and obj.customer else ""

    def get_assigned_admin_username(self, obj) -> str:
        return obj.assigned_admin.username if obj.assigned_admin_id and obj.assigned_admin else ""
