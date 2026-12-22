import logging

from django.conf import settings
from django.db.models import Q
from django.http import FileResponse
from rest_framework import permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.accounts.services import CustomerAccountError, customer_auth_payload

from .models import RegistrationSession
from .providers import IdentityProviderError
from .serializers import RegistrationSessionAdminSerializer
from .services import (
    RegistrationError,
    RegistrationNotFound,
    get_open_session_by_token,
    login_and_link_registration,
    process_verification_webhook,
    public_session_payload,
    review_registration,
    submit_registration,
)

logger = logging.getLogger("roomza.identity")


def _registration_account_response(session: RegistrationSession, *, status_code: int) -> Response:
    payload = public_session_payload(session)
    customer = session.customer
    if customer and customer.user_id:
        try:
            payload.update(customer_auth_payload(customer))
        except CustomerAccountError:
            pass
    return Response(payload, status=status_code)


class RegistrationSessionPublicView(APIView):
    permission_classes = [permissions.AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "identity_public"

    def get(self, request, token: str):
        try:
            session = get_open_session_by_token(token)
        except RegistrationNotFound as exc:
            return Response({"detail": str(exc), "code": exc.code}, status=exc.status_code)
        return Response(public_session_payload(session))


class RegistrationSubmitView(APIView):
    permission_classes = [permissions.AllowAny]
    parser_classes = [MultiPartParser, FormParser]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "identity_public"

    def post(self, request, token: str):
        try:
            session = get_open_session_by_token(token)
            session = submit_registration(session, data=request.data, files=request.FILES)
        except RegistrationError as exc:
            return Response({"detail": str(exc), "code": exc.code}, status=exc.status_code)
        except Exception as exc:
            logger.exception("Identity registration submission failed")
            return Response(
                {"detail": "Could not process your registration right now. Please try again.", "error": type(exc).__name__},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        return _registration_account_response(session, status_code=status.HTTP_201_CREATED)


class RegistrationLoginView(APIView):
    permission_classes = [permissions.AllowAny]
    parser_classes = [JSONParser, FormParser, MultiPartParser]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "customer_auth"

    def post(self, request, token: str):
        try:
            session = get_open_session_by_token(token)
            session = login_and_link_registration(
                session,
                identifier=str(request.data.get("identifier") or ""),
                password=str(request.data.get("password") or ""),
            )
        except RegistrationError as exc:
            return Response({"detail": str(exc), "code": exc.code}, status=exc.status_code)
        except Exception:
            logger.exception("Identity registration login/link failed")
            return Response(
                {"detail": "Could not link your account right now. Please try again."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        return _registration_account_response(session, status_code=status.HTTP_200_OK)


class IdentityWebhookView(APIView):
    permission_classes = [permissions.AllowAny]
    authentication_classes = []
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "identity_webhook"

    def post(self, request, provider: str):
        if not getattr(settings, "IDENTITY_WEBHOOK_SECRET", ""):
            return Response(
                {"detail": "Identity webhook secret is not configured."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        try:
            session = process_verification_webhook(provider, request.body, request.headers)
        except RegistrationNotFound as exc:
            return Response({"detail": str(exc), "code": exc.code}, status=exc.status_code)
        except IdentityProviderError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_403_FORBIDDEN)
        except RegistrationError as exc:
            return Response({"detail": str(exc), "code": exc.code}, status=exc.status_code)
        except Exception:
            logger.exception("Identity webhook processing failed for provider=%s", provider)
            return Response({"detail": "Webhook processing failed."}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
        return Response({"status": "received", "session_status": session.status, "session_id": session.id})


class AdminRegistrationViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = RegistrationSessionAdminSerializer
    permission_classes = [permissions.IsAdminUser]
    queryset = (
        RegistrationSession.objects.select_related("customer")
        .prefetch_related("audit_logs")
        .all()
    )

    def get_queryset(self):
        qs = super().get_queryset()
        status_filter = self.request.query_params.get("status")
        search = self.request.query_params.get("search")
        if status_filter and status_filter != "ALL":
            qs = qs.filter(status=status_filter)
        if search:
            qs = qs.filter(
                Q(full_name__icontains=search)
                | Q(email__icontains=search)
                | Q(whatsapp_number__icontains=search)
                | Q(customer__full_name__icontains=search)
            )
        return qs

    @action(detail=True, methods=["get"])
    def documents(self, request, pk=None):
        session = self.get_object()
        kind = str(request.query_params.get("kind") or "").strip()
        mapping = {
            "id_document": (session.id_document, session.id_document_content_type, "identity-document"),
            "selfie": (session.selfie, session.selfie_content_type, "selfie"),
        }
        if kind not in mapping:
            return Response({"detail": "Use kind=id_document or kind=selfie."}, status=status.HTTP_400_BAD_REQUEST)
        field, content_type, filename = mapping[kind]
        if not field:
            return Response({"detail": "Document is not available."}, status=status.HTTP_404_NOT_FOUND)
        try:
            handle = field.open("rb")
        except Exception:
            return Response({"detail": "Document storage is unavailable."}, status=status.HTTP_404_NOT_FOUND)
        return FileResponse(
            handle,
            content_type=content_type or "application/octet-stream",
            as_attachment=False,
            filename=f"{filename}-{session.pk}",
        )

    @action(detail=True, methods=["post"])
    def review(self, request, pk=None):
        session = self.get_object()
        decision = str(request.data.get("decision") or "").upper()
        note = str(request.data.get("note") or "").strip()
        if decision == "VERIFIED" and not note:
            return Response(
                {"detail": "A review note is required before approving a manual identity check."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            session = review_registration(session, decision=decision, note=note, admin_user=request.user)
        except RegistrationError as exc:
            return Response({"detail": str(exc), "code": exc.code}, status=exc.status_code)
        return Response(self.get_serializer(session).data)
