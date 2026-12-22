import json
import logging
from datetime import timedelta

from django.conf import settings
from django.db.models import CharField, Count, OuterRef, Q, Subquery, TextField, Value
from django.db.models.functions import Coalesce
from django.http import HttpResponse, HttpResponseForbidden
from django.utils import timezone
from rest_framework import permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from .client import WhatsAppError
from .models import SupportEscalation, WhatsAppConversation, WhatsAppMessage
from .serializers import (
    SupportEscalationSerializer,
    WhatsAppConversationSerializer,
    WhatsAppMessageSerializer,
)
from .services import (
    process_webhook_payload,
    send_admin_reply,
    verify_webhook_signature,
)

logger = logging.getLogger("roomza.whatsapp.views")


class WhatsAppWebhookView(APIView):
    permission_classes = [permissions.AllowAny]
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "whatsapp_webhook"

    def get(self, request):
        mode = request.query_params.get("hub.mode")
        token = request.query_params.get("hub.verify_token")
        challenge = request.query_params.get("hub.challenge", "")
        expected = str(getattr(settings, "WHATSAPP_VERIFY_TOKEN", "") or "")
        if not expected:
            return HttpResponse("WhatsApp verify token is not configured.", status=503, content_type="text/plain")
        if mode == "subscribe" and token and expected and token == expected:
            return HttpResponse(challenge, content_type="text/plain")
        return HttpResponseForbidden("Webhook verification failed.")

    def post(self, request):
        if not getattr(settings, "META_APP_SECRET", ""):
            return Response(
                {"detail": "Meta app secret is not configured; webhook rejected."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        signature = request.headers.get("X-Hub-Signature-256")
        if not verify_webhook_signature(request.body, signature):
            return Response({"detail": "Invalid webhook signature."}, status=status.HTTP_403_FORBIDDEN)
        try:
            payload = json.loads(request.body.decode("utf-8") or "{}")
        except Exception:
            return Response({"detail": "Invalid JSON payload."}, status=status.HTTP_400_BAD_REQUEST)
        try:
            summary = process_webhook_payload(payload)
        except Exception:
            logger.exception("Unexpected error while processing WhatsApp webhook")
            return Response({"status": "received"}, status=status.HTTP_200_OK)
        return Response({"status": "received", "summary": summary}, status=status.HTTP_200_OK)


def _conversation_queryset():
    latest = WhatsAppMessage.objects.filter(conversation=OuterRef("pk")).order_by("-created_at", "-id")
    return (
        WhatsAppConversation.objects.select_related("customer", "assigned_admin")
        .annotate(
            last_message_body=Coalesce(
                Subquery(latest.values("body")[:1]),
                Value(""),
                output_field=TextField(),
            ),
            last_message_direction=Coalesce(
                Subquery(latest.values("direction")[:1]),
                Value(""),
                output_field=CharField(),
            ),
            open_escalations_count=Count(
                "escalations",
                filter=Q(escalations__status__in=["OPEN", "IN_PROGRESS"]),
                distinct=True,
            ),
        )
        .all()
    )


class AdminConversationViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = WhatsAppConversationSerializer
    permission_classes = [permissions.IsAdminUser]

    def get_queryset(self):
        qs = _conversation_queryset()
        params = self.request.query_params
        search = (params.get("search") or "").strip()
        if search:
            qs = qs.filter(
                Q(phone_number__icontains=search)
                | Q(profile_name__icontains=search)
                | Q(customer__full_name__icontains=search)
                | Q(customer__email__icontains=search)
            )
        takeover = (params.get("human_takeover") or "").strip().lower()
        if takeover in ("1", "true", "yes"):
            qs = qs.filter(human_takeover=True)
        elif takeover in ("0", "false", "no"):
            qs = qs.filter(human_takeover=False)
        return qs

    @action(detail=True, methods=["get"])
    def messages(self, request, pk=None):
        conversation = self.get_object()
        try:
            limit = min(max(int(request.query_params.get("limit", 200)), 1), 500)
        except ValueError:
            limit = 200
        qs = conversation.messages.order_by("-created_at", "-id")[:limit]
        items = list(qs)
        items.reverse()
        return Response(WhatsAppMessageSerializer(items, many=True).data)

    @action(detail=True, methods=["post"])
    def takeover(self, request, pk=None):
        conversation = self.get_object()
        conversation.human_takeover = True
        conversation.takeover_at = timezone.now()
        conversation.assigned_admin = request.user
        conversation.save(update_fields=["human_takeover", "takeover_at", "assigned_admin", "updated_at"])
        return Response(self.get_serializer(self.get_queryset().get(pk=conversation.pk)).data)

    @action(detail=True, methods=["post"])
    def release(self, request, pk=None):
        conversation = self.get_object()
        conversation.human_takeover = False
        conversation.takeover_at = None
        conversation.assigned_admin = None
        conversation.save(update_fields=["human_takeover", "takeover_at", "assigned_admin", "updated_at"])
        return Response(self.get_serializer(self.get_queryset().get(pk=conversation.pk)).data)

    @action(detail=True, methods=["post"])
    def reply(self, request, pk=None):
        conversation = self.get_object()
        body = str(request.data.get("body") or "").strip()
        if not body:
            return Response({"detail": "Reply body is required."}, status=status.HTTP_400_BAD_REQUEST)
        if not conversation.human_takeover:
            conversation.human_takeover = True
            conversation.takeover_at = timezone.now()
            conversation.assigned_admin = request.user
            conversation.save(update_fields=["human_takeover", "takeover_at", "assigned_admin", "updated_at"])
        try:
            message = send_admin_reply(conversation, body, admin_user=request.user)
        except WhatsAppError as exc:
            return Response(
                {"detail": f"WhatsApp could not send the reply: {exc}"},
                status=status.HTTP_502_BAD_GATEWAY,
            )
        return Response(WhatsAppMessageSerializer(message).data, status=status.HTTP_201_CREATED)


class AdminEscalationViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = SupportEscalationSerializer
    permission_classes = [permissions.IsAdminUser]

    def get_queryset(self):
        qs = SupportEscalation.objects.select_related(
            "conversation", "customer", "assigned_admin"
        ).all()
        status_filter = (self.request.query_params.get("status") or "").strip().upper()
        if status_filter and status_filter != "ALL":
            qs = qs.filter(status=status_filter)
        search = (self.request.query_params.get("search") or "").strip()
        if search:
            qs = qs.filter(
                Q(reason__icontains=search)
                | Q(details__icontains=search)
                | Q(booking_reference__icontains=search)
                | Q(conversation__phone_number__icontains=search)
                | Q(customer__full_name__icontains=search)
            )
        return qs

    @action(detail=True, methods=["post"])
    def assign(self, request, pk=None):
        escalation = self.get_object()
        escalation.assigned_admin = request.user
        if escalation.status == SupportEscalation.STATUS_OPEN:
            escalation.status = SupportEscalation.STATUS_IN_PROGRESS
        escalation.save(update_fields=["assigned_admin", "status", "updated_at"])
        return Response(self.get_serializer(escalation).data)

    @action(detail=True, methods=["post"])
    def resolve(self, request, pk=None):
        escalation = self.get_object()
        note = str(request.data.get("note") or "").strip()
        if not note:
            return Response({"detail": "A resolution note is required."}, status=status.HTTP_400_BAD_REQUEST)
        escalation.resolution_note = note[:2000]
        escalation.status = SupportEscalation.STATUS_RESOLVED
        escalation.assigned_admin = escalation.assigned_admin or request.user
        escalation.resolved_at = timezone.now()
        escalation.save(
            update_fields=["resolution_note", "status", "assigned_admin", "resolved_at", "updated_at"]
        )
        return Response(self.get_serializer(escalation).data)


class AdminWhatsAppStatsView(APIView):
    permission_classes = [permissions.IsAdminUser]

    def get(self, request):
        now = timezone.now()
        start_of_day = timezone.localtime(now).replace(hour=0, minute=0, second=0, microsecond=0)
        last_24h = now - timedelta(hours=24)
        return Response(
            {
                "open_escalations": SupportEscalation.objects.filter(
                    status=SupportEscalation.STATUS_OPEN
                ).count(),
                "in_progress_escalations": SupportEscalation.objects.filter(
                    status=SupportEscalation.STATUS_IN_PROGRESS
                ).count(),
                "human_takeover_conversations": WhatsAppConversation.objects.filter(
                    human_takeover=True
                ).count(),
                "conversations_today": WhatsAppConversation.objects.filter(
                    last_message_at__gte=start_of_day
                ).count(),
                "failed_outbound_last_24h": WhatsAppMessage.objects.filter(
                    direction=WhatsAppMessage.DIRECTION_OUTBOUND,
                    status=WhatsAppMessage.STATUS_FAILED,
                    created_at__gte=last_24h,
                ).count(),
                "whatsapp_configured": bool(
                    getattr(settings, "WHATSAPP_ACCESS_TOKEN", "")
                    and getattr(settings, "WHATSAPP_PHONE_NUMBER_ID", "")
                    and getattr(settings, "META_APP_SECRET", "")
                    and getattr(settings, "WHATSAPP_VERIFY_TOKEN", "")
                ),
            }
        )
