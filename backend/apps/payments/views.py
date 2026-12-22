import hmac
import logging
from uuid import UUID

from django.conf import settings
from django.db.models import Q
from rest_framework import permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.services import get_customer_for_user
from apps.bookings.models import Booking
from apps.bookings.serializers import BookingPublicSerializer

from .models import PaymentTransaction
from .momo import MomoConfigurationError
from .serializers import (
    PaymentAdminSerializer,
    PaymentInitiateSerializer,
    PaymentPublicSerializer,
)
from .services import (
    PaymentError,
    initiate_momo_payment,
    refresh_payment_transaction,
    refresh_refund_status,
    request_refund,
)

logger = logging.getLogger("roomza.payments")


def _require_linked_customer(request):
    customer = get_customer_for_user(request.user)
    if not customer:
        return None, Response(
            {
                "detail": "A ROOMZA customer account is required. Please log in or register first.",
                "code": "customer_account_required",
            },
            status=status.HTTP_403_FORBIDDEN,
        )
    return customer, None


def _resolve_booking(customer, *, access_token=None, booking_reference: str | None = None) -> Booking | None:
    qs = Booking.objects.select_related("property", "property__location", "customer").filter(customer=customer)
    if access_token:
        try:
            return qs.filter(access_token=access_token).first()
        except Exception:
            return None
    if booking_reference:
        return qs.filter(reference=booking_reference.strip().upper()).first()
    return None


def _public_booking(booking: Booking, request, *, reveal: bool) -> dict:
    return BookingPublicSerializer(
        booking,
        context={"request": request, "allow_access_reveal": reveal},
    ).data


class MomoInitiateView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        customer, error_response = _require_linked_customer(request)
        if error_response:
            return error_response
        if not customer.identity_verified:
            return Response(
                {
                    "detail": "Identity verification must be completed before payment can be initiated.",
                    "code": "identity_verification_required",
                },
                status=status.HTTP_403_FORBIDDEN,
            )
        serializer = PaymentInitiateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        token = data.get("access_token") or data.get("booking_token")
        booking = _resolve_booking(
            customer,
            access_token=token,
            booking_reference=data.get("booking_reference"),
        )
        if not booking:
            return Response(
                {"detail": "No reservation matched those details."},
                status=status.HTTP_404_NOT_FOUND,
            )

        try:
            tx = initiate_momo_payment(
                booking=booking,
                phone=data["phone"],
                idempotency_key=data.get("idempotency_key"),
            )
        except MomoConfigurationError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        except PaymentError as exc:
            return Response({"detail": str(exc), "code": exc.code}, status=exc.status_code)

        booking.refresh_from_db()
        return Response(
            {
                "message": "Payment request sent. Please check your MTN MoMo phone and approve the transaction.",
                "payment": PaymentPublicSerializer(tx).data,
                "booking": _public_booking(booking, request, reveal=False),
            },
            status=status.HTTP_201_CREATED,
        )


class MomoStatusView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        customer, error_response = _require_linked_customer(request)
        if error_response:
            return error_response
        payment_reference = (
            request.query_params.get("payment_reference")
            or request.query_params.get("reference")
            or ""
        ).strip()
        token = (request.query_params.get("access_token") or request.query_params.get("token") or "").strip()
        booking_reference = (request.query_params.get("booking_reference") or "").strip()

        tx = None
        booking = None
        tx_queryset = PaymentTransaction.objects.select_related(
            "booking", "booking__property", "booking__customer"
        ).filter(booking__customer=customer)

        if payment_reference:
            tx = tx_queryset.filter(reference=payment_reference).first()
            booking = tx.booking if tx else None
        elif token or booking_reference:
            booking = _resolve_booking(
                customer,
                access_token=token or None,
                booking_reference=booking_reference or None,
            )
            if booking:
                tx = tx_queryset.filter(booking=booking).order_by("-created_at").first()
        else:
            return Response(
                {"detail": "Provide payment_reference, access_token or booking_reference."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not booking:
            return Response({"detail": "No reservation matched those details."}, status=status.HTTP_404_NOT_FOUND)
        if not tx:
            return Response({"detail": "No payment has been initiated for this booking."}, status=status.HTTP_404_NOT_FOUND)

        if tx.status in (
            PaymentTransaction.STATUS_INITIATED,
            PaymentTransaction.STATUS_PENDING,
            PaymentTransaction.STATUS_EXPIRED,
            PaymentTransaction.STATUS_REFUND_PENDING,
        ):
            try:
                tx = refresh_payment_transaction(tx, source="status")
            except Exception as exc:
                logger.warning("Status refresh failed for %s: %s", tx.reference, exc)

        booking.refresh_from_db()
        return Response(
            {
                "payment": PaymentPublicSerializer(tx).data,
                "booking": _public_booking(booking, request, reveal=True),
            }
        )


class MomoCallbackView(APIView):
    """Receives MTN MoMo callbacks (POST or PUT) as a signal only.

    The callback body is never trusted. The transaction is always verified by
    calling the MTN MoMo status endpoint before a booking can be confirmed.
    """

    permission_classes = [permissions.AllowAny]
    authentication_classes = []

    def post(self, request, reference_id=None):
        return self._handle(request, reference_id=reference_id)

    def put(self, request, reference_id=None):
        return self._handle(request, reference_id=reference_id)

    def _handle(self, request, reference_id=None):
        configured_secret = str(getattr(settings, "MOMO_CALLBACK_SECRET", "") or "")
        if configured_secret:
            provided = (
                request.query_params.get("secret")
                or request.headers.get("X-Callback-Secret")
                or request.headers.get("X-Momo-Secret")
                or ""
            )
            if not hmac.compare_digest(configured_secret, str(provided)):
                return Response({"detail": "Invalid callback secret."}, status=status.HTTP_403_FORBIDDEN)

        payload = request.data if isinstance(request.data, dict) else {}
        ref = (
            reference_id
            or request.query_params.get("reference_id")
            or payload.get("referenceId")
            or payload.get("reference_id")
            or ""
        )
        ref = str(ref).strip()

        tx = None
        if ref:
            try:
                UUID(ref)
                tx = PaymentTransaction.objects.select_related("booking").filter(momo_reference_id=ref).first()
            except (ValueError, TypeError):
                tx = None
            if not tx:
                tx = PaymentTransaction.objects.select_related("booking").filter(reference=ref).first()
            if not tx:
                try:
                    UUID(ref)
                    tx = PaymentTransaction.objects.select_related("booking").filter(refund_reference_id=ref).first()
                except (ValueError, TypeError):
                    tx = None

        if not tx:
            return Response({"detail": "Unknown payment transaction."}, status=status.HTTP_404_NOT_FOUND)

        if tx.callback_payload:
            tx.callback_payload = {**tx.callback_payload, "latest": payload}
        else:
            tx.callback_payload = payload
        tx.save(update_fields=["callback_payload", "updated_at"])

        from .services import log_payment

        log_payment(tx, "callback.received", "MTN MoMo callback received; starting independent verification.", payload=payload)

        try:
            if tx.status == PaymentTransaction.STATUS_REFUND_PENDING and tx.refund_reference_id:
                try:
                    UUID(ref)
                    if str(tx.refund_reference_id) == ref:
                        tx = refresh_refund_status(tx, source="callback")
                        return Response({"status": "received", "payment_status": tx.status, "refund_status": tx.refund_status})
                except (ValueError, TypeError):
                    pass
            tx = refresh_payment_transaction(tx, source="callback", force=True)
        except Exception as exc:
            logger.exception("Callback reconciliation failed for %s", tx.reference)
            log_payment(tx, "callback.verification_error", str(exc), payload={"error": str(exc)}, level="ERROR")
            return Response({"status": "received", "verified": False})

        return Response({"status": "received", "payment_status": tx.status})


class AdminPaymentViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = PaymentAdminSerializer
    permission_classes = [permissions.IsAdminUser]
    queryset = PaymentTransaction.objects.select_related(
        "booking", "booking__property", "booking__property__location", "booking__customer"
    ).prefetch_related("logs")

    def get_queryset(self):
        qs = super().get_queryset()
        status_filter = self.request.query_params.get("status")
        flagged = self.request.query_params.get("flagged")
        booking_id = self.request.query_params.get("booking")
        search = self.request.query_params.get("search")
        if status_filter and status_filter != "ALL":
            qs = qs.filter(status=status_filter)
        if flagged in ("true", "1", "yes"):
            qs = qs.filter(Q(flagged_for_review=True) | Q(status=PaymentTransaction.STATUS_LATE_PAYMENT))
        if booking_id:
            qs = qs.filter(booking_id=booking_id)
        if search:
            qs = qs.filter(
                Q(reference__icontains=search)
                | Q(momo_reference_id__icontains=search)
                | Q(momo_financial_transaction_id__icontains=search)
                | Q(phone__icontains=search)
                | Q(booking__reference__icontains=search)
                | Q(booking__customer__full_name__icontains=search)
                | Q(booking__customer__email__icontains=search)
                | Q(booking__customer__phone__icontains=search)
                | Q(booking__property__title__icontains=search)
            )
        return qs

    @action(detail=True, methods=["post"])
    def refresh(self, request, pk=None):
        tx = self.get_object()
        try:
            if tx.status == PaymentTransaction.STATUS_REFUND_PENDING:
                tx = refresh_refund_status(tx, source="admin")
            else:
                tx = refresh_payment_transaction(tx, source="admin", force=True)
        except Exception as exc:
            return Response({"detail": f"Could not verify payment with MTN MoMo: {exc}"}, status=status.HTTP_502_BAD_GATEWAY)
        return Response(self.get_serializer(tx).data)

    @action(detail=True, methods=["post"])
    def refund(self, request, pk=None):
        tx = self.get_object()
        reason = str(request.data.get("reason") or "").strip()
        try:
            tx = request_refund(tx, reason=reason, admin_user=request.user)
        except MomoConfigurationError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        except PaymentError as exc:
            return Response({"detail": str(exc), "code": exc.code}, status=exc.status_code)
        return Response(self.get_serializer(tx).data)
