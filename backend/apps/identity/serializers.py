from rest_framework import serializers

from apps.core.crypto import decrypt_text

from .models import IdentityAuditLog, RegistrationSession


class RegistrationAuditLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = IdentityAuditLog
        fields = ["id", "action", "message", "payload", "created_at"]


class RegistrationSessionAdminSerializer(serializers.ModelSerializer):
    residential_address = serializers.SerializerMethodField()
    has_id_document = serializers.SerializerMethodField()
    has_selfie = serializers.SerializerMethodField()
    customer_name = serializers.CharField(source="customer.full_name", read_only=True, default="")
    customer_identity_status = serializers.CharField(source="customer.identity_status", read_only=True, default="")
    audit_logs = RegistrationAuditLogSerializer(many=True, read_only=True)

    class Meta:
        model = RegistrationSession
        fields = [
            "id",
            "whatsapp_number",
            "full_name",
            "email",
            "residential_address",
            "consent_at",
            "status",
            "provider",
            "provider_reference",
            "result_summary",
            "has_id_document",
            "has_selfie",
            "documents_purged_at",
            "customer",
            "customer_name",
            "customer_identity_status",
            "expires_at",
            "submitted_at",
            "completed_at",
            "verified_at",
            "created_at",
            "updated_at",
            "audit_logs",
        ]

    def get_residential_address(self, obj) -> str:
        if not obj.residential_address_encrypted:
            return ""
        try:
            return decrypt_text(obj.residential_address_encrypted)
        except Exception:
            return "[unable to decrypt]"

    def get_has_id_document(self, obj) -> bool:
        return bool(obj.id_document)

    def get_has_selfie(self, obj) -> bool:
        return bool(obj.selfie)
