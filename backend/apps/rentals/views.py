"""Rental marketplace APIs: public browsing, tenants, landlords and admin."""

from __future__ import annotations

from pathlib import Path
from uuid import UUID

from django.conf import settings
from django.db import transaction
from django.db.models import F, Q
from django.http import FileResponse, HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.services import get_customer_for_user
from apps.payments.momo import MomoError

from . import notifications, payments, services
from .audit import log_rental_audit
from .fees import quote_rental_fees
from .models import (
    LandlordIncident,
    LandlordProfile,
    LandlordSettlement,
    RentalApplication,
    RentalAuditLog,
    RentalDispute,
    RentalFee,
    RentalFeeRule,
    RentalLedgerAdjustment,
    RentalPenaltyRule,
    RentalProperty,
    RentalPropertyPhoto,
    RentalRefund,
    RentalSettlementLedger,
    RentalTransaction,
    ViewingRequest,
)
from .serializers import (
    LandlordIncidentSerializer,
    LandlordProfileSerializer,
    LandlordRegistrationSerializer,
    LandlordSettlementCreateSerializer,
    LandlordSettlementSerializer,
    LandlordPropertySerializer,
    RentalAdminPropertySerializer,
    RentalAdminPropertyWriteSerializer,
    RentalAdminTransactionSerializer,
    RentalAdminViewingRequestSerializer,
    RentalApplicationCreateSerializer,
    RentalApplicationSerializer,
    RentalDisputeCreateSerializer,
    RentalDisputeSerializer,
    RentalLedgerAdjustmentCreateSerializer,
    RentalLedgerAdjustmentSerializer,
    RentalFeeRuleSerializer,
    RentalFeeSerializer,
    RentalFeedbackSerializer,
    RentalLandlordViewingRequestSerializer,
    RentalSettlementLedgerSerializer,
    RentalPaymentInitiateSerializer,
    RentalPenaltyRuleSerializer,
    RentalPropertyPhotoSerializer,
    RentalPropertyPublicSerializer,
    RentalPropertyWriteSerializer,
    RentalRefundRequestSerializer,
    RentalRefundSerializer,
    RentalTransactionSerializer,
    RentalViewingRequestSerializer,
    ViewingRequestCreateSerializer,
)


def _error(exc: services.RentalError) -> Response:
    return Response({"detail": str(exc), "code": exc.code}, status=exc.status_code)


def _linked_customer(request):
    customer = get_customer_for_user(request.user)
    if not customer:
        raise services.RentalError(
            "A ROOMZA customer account is required. Please sign in or register first.",
            code="customer_account_required",
            status_code=403,
        )
    return customer


def _verified_customer(request):
    customer = _linked_customer(request)
    services._require_customer_verified(customer)
    return customer


def _tenant_viewing_context(request):
    return {"request": request, "include_landlord_contact": True}


def _application_context(request, customer=None, application=None):
    include = bool(
        customer is not None
        and (application is None or application.tenant_id == customer.id)
    )
    return {"request": request, "include_landlord_contact": include}


def _landlord_for_request(request, *, allow_suspended: bool = False):
    customer = _verified_customer(request)
    profile = services.get_landlord_for_customer(customer)
    if not profile:
        raise services.RentalError(
            "Register as a ROOMZA landlord first.",
            code="landlord_registration_required",
            status_code=403,
        )
    if not allow_suspended:
        services._require_landlord_active(profile, allow_pending=True)
    return profile


def _viewing_qs():
    return (
        ViewingRequest.objects.select_related(
            "tenant",
            "rental_property",
            "rental_property__location",
            "rental_property__landlord",
            "rental_property__landlord__customer",
            "reservation_fee",
            "reservation_fee__fee_rule",
            "appointment",
            "application",
        )
        .prefetch_related("rental_property__photos", "reservation_fee__transactions")
    )


def _application_qs():
    return (
        RentalApplication.objects.select_related(
            "tenant",
            "rental_property",
            "rental_property__location",
            "rental_property__landlord",
            "rental_property__landlord__customer",
            "viewing_request",
        )
        .prefetch_related("rental_property__photos", "fees", "fees__transactions")
    )


def _admin_property_qs():
    return (
        RentalProperty.objects.select_related(
            "landlord", "landlord__customer", "location", "approved_by"
        )
        .prefetch_related("photos")
        .order_by("-created_at")
    )


class PublicRentalPropertyViewSet(viewsets.ReadOnlyModelViewSet):
    permission_classes = [permissions.AllowAny]
    serializer_class = RentalPropertyPublicSerializer
    lookup_field = "slug"

    def get_queryset(self):
        qs = (
            RentalProperty.objects.filter(moderation_status="APPROVED", archived_at__isnull=True)
            .select_related("landlord", "location")
            .prefetch_related("photos")
            .order_by("-featured", "-created_at", "title")
        )
        qs = qs.filter(availability_status__in=["AVAILABLE", "RESERVED"])
        params = self.request.query_params
        location = params.get("location")
        if location and location != "all":
            qs = qs.filter(Q(location__slug=location) | Q(location__id=location if str(location).isdigit() else 0))
        property_type = params.get("property_type")
        if property_type and property_type != "ALL":
            qs = qs.filter(property_type=str(property_type).upper())
        furnished = params.get("furnished")
        if furnished and furnished != "ALL":
            qs = qs.filter(furnished=str(furnished).upper())
        min_bedrooms = params.get("min_bedrooms")
        if min_bedrooms and str(min_bedrooms).isdigit():
            qs = qs.filter(bedrooms__gte=int(min_bedrooms))
        min_bathrooms = params.get("min_bathrooms")
        if min_bathrooms:
            try:
                qs = qs.filter(bathrooms__gte=float(min_bathrooms))
            except ValueError:
                pass
        min_rent = params.get("min_rent")
        if min_rent:
            try:
                qs = qs.filter(monthly_rent__gte=min_rent)
            except Exception:
                pass
        max_rent = params.get("max_rent")
        if max_rent:
            try:
                qs = qs.filter(monthly_rent__lte=max_rent)
            except Exception:
                pass
        if params.get("featured") in ("true", "1", "yes"):
            qs = qs.filter(featured=True)
        availability = params.get("availability_status")
        if availability and availability != "ALL":
            qs = qs.filter(availability_status=str(availability).upper())
        search = str(params.get("search") or "").strip()
        if search:
            qs = qs.filter(
                Q(title__icontains=search)
                | Q(description__icontains=search)
                | Q(town__icontains=search)
                | Q(neighbourhood__icontains=search)
                | Q(location__name__icontains=search)
                | Q(amenities__icontains=search)
            )
        return qs

    def retrieve(self, request, *args, **kwargs):
        instance = self.get_object()
        RentalProperty.objects.filter(pk=instance.pk).update(view_count=F("view_count") + 1)
        instance.view_count = (instance.view_count or 0) + 1
        return Response(self.get_serializer(instance).data)


class RentalOwnershipDocumentView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, pk: int):
        prop = (
            RentalProperty.objects.select_related("landlord", "landlord__customer")
            .filter(pk=pk)
            .first()
        )
        if not prop or not prop.ownership_document:
            return Response({"detail": "Ownership document not found."}, status=status.HTTP_404_NOT_FOUND)
        allowed = bool(request.user.is_staff or request.user.is_superuser)
        if not allowed:
            customer = get_customer_for_user(request.user)
            allowed = bool(customer and prop.landlord.customer_id == customer.id)
        if not allowed:
            return Response({"detail": "Ownership document not found."}, status=status.HTTP_404_NOT_FOUND)
        file_handle = prop.ownership_document.open("rb")
        response = FileResponse(file_handle, content_type="application/octet-stream")
        response["Content-Disposition"] = f'attachment; filename="ownership-document-{prop.pk}{Path(prop.ownership_document.name).suffix}"'
        response["Cache-Control"] = "private, no-store"
        return response


class RentalPhotoImageView(APIView):
    permission_classes = [permissions.AllowAny]

    def get(self, request, pk: int):
        photo = get_object_or_404(RentalPropertyPhoto.objects.select_related("property", "property__landlord"), pk=pk)
        prop = photo.property
        public_allowed = prop.is_published
        if not public_allowed:
            allowed = bool(
                request.user
                and request.user.is_authenticated
                and (request.user.is_staff or request.user.is_superuser)
            )
            if not allowed and request.user and request.user.is_authenticated:
                customer = get_customer_for_user(request.user)
                allowed = bool(customer and prop.landlord.customer_id == customer.id)
            if not allowed:
                return Response({"detail": "Photo not found."}, status=status.HTTP_404_NOT_FOUND)
        if not photo.image:
            if photo.external_url and public_allowed:
                return HttpResponseRedirect(photo.external_url)
            return Response({"detail": "Photo file not found."}, status=status.HTTP_404_NOT_FOUND)
        file_handle = photo.image.open("rb")
        response = FileResponse(file_handle, content_type=photo.content_type or "application/octet-stream")
        response["Cache-Control"] = "public, max-age=300" if public_allowed else "private, no-store"
        return response


class RentalFeeQuoteView(APIView):
    permission_classes = [permissions.AllowAny]

    def get(self, request, slug: str):
        prop = get_object_or_404(
            RentalProperty.objects.select_related("landlord", "location"),
            slug=slug,
            moderation_status="APPROVED",
            archived_at__isnull=True,
        )
        if not prop.is_public:
            return Response({"detail": "Rental property not found."}, status=status.HTTP_404_NOT_FOUND)
        raw_types = request.query_params.get("fee_types") or request.query_params.get("fee_type") or ""
        fee_types = [item.strip().upper() for item in str(raw_types).split(",") if item.strip()] or None
        try:
            quotes = quote_rental_fees(prop, fee_types)
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(
            {
                "property_slug": prop.slug,
                "property_title": prop.title,
                "monthly_rent": str(prop.monthly_rent),
                "currency": prop.currency,
                "fees": quotes,
                "note": (
                    "Fees are disclosed before payment. Reservation fee refundability and processing follow "
                    "the configured fee rule and ROOMZA admin review. Finder's and listing fees are only "
                    "charged when their configured conditions are met."
                ),
            }
        )


class CreateRentalViewingRequestView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, slug: str):
        try:
            customer = _verified_customer(request)
            serializer = ViewingRequestCreateSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            prop = get_object_or_404(
                RentalProperty.objects.select_related("landlord", "location"),
                slug=slug,
                moderation_status="APPROVED",
                archived_at__isnull=True,
            )
            viewing = services.create_viewing_request(
                customer,
                prop,
                preferred_datetime=serializer.validated_data["preferred_datetime"],
                actor_user=request.user,
            )
            fresh = _viewing_qs().get(pk=viewing.pk)
            return Response(
                RentalViewingRequestSerializer(fresh, context=_tenant_viewing_context(request)).data,
                status=status.HTTP_201_CREATED,
            )
        except services.RentalError as exc:
            return _error(exc)


class MyRentalViewingRequestListView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        try:
            customer = _linked_customer(request)
            services.expire_overdue_viewing_requests()
            status_filter = request.query_params.get("status")
            qs = _viewing_qs().filter(tenant=customer).order_by("-created_at")
            if status_filter and status_filter != "ALL":
                qs = qs.filter(status=status_filter)
            return Response(RentalViewingRequestSerializer(qs, many=True, context=_tenant_viewing_context(request)).data)
        except services.RentalError as exc:
            return _error(exc)


class RentalViewingRequestDetailView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, reference: str):
        try:
            customer = _linked_customer(request)
            services.expire_overdue_viewing_requests()
            viewing = _viewing_qs().filter(reference=reference.upper(), tenant=customer).first()
            if not viewing:
                return Response({"detail": "Viewing request not found."}, status=status.HTTP_404_NOT_FOUND)
            return Response(RentalViewingRequestSerializer(viewing, context=_tenant_viewing_context(request)).data)
        except services.RentalError as exc:
            return _error(exc)


class RentalViewingRequestCancelView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, reference: str):
        try:
            customer = _linked_customer(request)
            viewing = services.cancel_viewing_request(
                customer,
                reference,
                reason=str(request.data.get("reason") or request.data.get("detail") or ""),
                actor_user=request.user,
            )
            fresh = _viewing_qs().get(pk=viewing.pk)
            return Response(RentalViewingRequestSerializer(fresh, context=_tenant_viewing_context(request)).data)
        except services.RentalError as exc:
            return _error(exc)


class RentalViewingRequestFeedbackView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, reference: str):
        try:
            customer = _linked_customer(request)
            serializer = RentalFeedbackSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            viewing = services.submit_tenant_feedback(
                customer,
                reference,
                feedback=serializer.validated_data["feedback"],
                note=serializer.validated_data.get("note", ""),
                actor_user=request.user,
            )
            fresh = _viewing_qs().get(pk=viewing.pk)
            return Response(RentalViewingRequestSerializer(fresh, context=_tenant_viewing_context(request)).data)
        except services.RentalError as exc:
            return _error(exc)


class RentalApplicationCreateView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        try:
            customer = _verified_customer(request)
            serializer = RentalApplicationCreateSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            application = services.submit_rental_application(
                customer,
                serializer.validated_data["viewing_reference"],
                message=serializer.validated_data.get("message", ""),
                move_in_date=serializer.validated_data.get("move_in_date"),
                actor_user=request.user,
            )
            fresh = _application_qs().get(pk=application.pk)
            return Response(
                RentalApplicationSerializer(fresh, context=_application_context(request, customer, fresh)).data,
                status=status.HTTP_201_CREATED,
            )
        except services.RentalError as exc:
            return _error(exc)


class MyRentalApplicationListView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        try:
            customer = _linked_customer(request)
            qs = _application_qs().filter(tenant=customer).order_by("-created_at")
            return Response(RentalApplicationSerializer(qs, many=True, context=_application_context(request, customer)).data)
        except services.RentalError as exc:
            return _error(exc)


def _visible_application(customer, pk):
    application = _application_qs().filter(pk=pk).first()
    if not application:
        return None
    if application.tenant_id == customer.id or application.rental_property.landlord.customer_id == customer.id:
        return application
    return None


class RentalApplicationDetailView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, pk: int):
        customer = get_customer_for_user(request.user)
        if not customer:
            return Response({"detail": "Customer account required."}, status=status.HTTP_403_FORBIDDEN)
        application = _visible_application(customer, pk)
        if not application:
            return Response({"detail": "Rental application not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response(RentalApplicationSerializer(application, context=_application_context(request, customer, application)).data)


class RentalApplicationConfirmCompletionView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk: int):
        try:
            customer = _linked_customer(request)
            application = RentalApplication.objects.filter(pk=pk).first()
            if not application:
                return Response({"detail": "Rental application not found."}, status=status.HTTP_404_NOT_FOUND)
            application = services.confirm_rental_completion(
                pk,
                role="TENANT",
                customer=customer,
                actor_user=request.user,
                evidence_note=str(request.data.get("note") or ""),
            )
            fresh = _application_qs().get(pk=application.pk)
            return Response(RentalApplicationSerializer(fresh, context=_application_context(request, customer, fresh)).data)
        except services.RentalError as exc:
            return _error(exc)


class RentalApplicationCancelView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk: int):
        try:
            customer = _linked_customer(request)
            application = RentalApplication.objects.select_related("rental_property", "rental_property__landlord").filter(pk=pk).first()
            if not application:
                return Response({"detail": "Rental application not found."}, status=status.HTTP_404_NOT_FOUND)
            if application.tenant_id == customer.id:
                role = "TENANT"
            elif application.rental_property.landlord.customer_id == customer.id:
                role = "LANDLORD"
            else:
                return Response({"detail": "Rental application not found."}, status=status.HTTP_404_NOT_FOUND)
            application = services.cancel_rental_application(
                pk,
                actor_role=role,
                customer=customer,
                reason=str(request.data.get("reason") or ""),
                actor_user=request.user,
            )
            fresh = _application_qs().get(pk=application.pk)
            return Response(RentalApplicationSerializer(fresh, context=_application_context(request, customer, fresh)).data)
        except services.RentalError as exc:
            return _error(exc)


def _payment_response(tx: RentalTransaction, request, *, message: str = ""):
    fee = RentalFee.objects.select_related("rental_property", "landlord", "tenant", "rental_application").get(pk=tx.rental_fee_id)
    payload = {
        "payment": RentalTransactionSerializer(tx).data,
        "fee": RentalFeeSerializer(fee, context={"request": request}).data,
    }
    if message:
        payload["message"] = message
    if fee.viewing_request_id:
        viewing = _viewing_qs().get(pk=fee.viewing_request_id)
        payload["viewing_request"] = RentalViewingRequestSerializer(viewing, context=_tenant_viewing_context(request)).data
    if fee.rental_application_id:
        application = _application_qs().get(pk=fee.rental_application_id)
        payload["rental_application"] = RentalApplicationSerializer(
            application, context=_application_context(request, fee.tenant, application)
        ).data
    return payload


class RentalPaymentInitiateView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        try:
            customer = _verified_customer(request)
            serializer = RentalPaymentInitiateSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            fee = RentalFee.objects.filter(pk=serializer.validated_data["fee_id"]).first()
            if not fee:
                return Response({"detail": "Rental fee not found."}, status=status.HTTP_404_NOT_FOUND)
            tx = payments.initiate_rental_momo_payment(
                fee=fee,
                phone=serializer.validated_data["phone"],
                idempotency_key=serializer.validated_data.get("idempotency_key"),
                actor_customer=customer,
            )
            payload = _payment_response(
                tx,
                request,
                message="Rental payment request sent. Approve the MTN MoMo prompt on your phone; payment is not complete until verified.",
            )
            return Response(payload, status=status.HTTP_201_CREATED)
        except services.RentalError as exc:
            return _error(exc)
        except payments.RentalPaymentError as exc:
            return Response({"detail": str(exc), "code": exc.code}, status=exc.status_code)


class RentalPaymentStatusView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        try:
            customer = _linked_customer(request)
        except services.RentalError as exc:
            return _error(exc)
        payment_reference = str(request.query_params.get("payment_reference") or request.query_params.get("reference") or "").strip()
        fee_id = str(request.query_params.get("fee_id") or "").strip()
        tx = None
        fee = None
        if payment_reference:
            tx = RentalTransaction.objects.select_related("rental_fee").filter(
                reference=payment_reference, payer_customer=customer
            ).first()
            if tx:
                fee = tx.rental_fee
        elif fee_id.isdigit():
            fee = RentalFee.objects.select_related("tenant", "landlord__customer").filter(pk=int(fee_id)).first()
            if fee and fee.payer_customer and fee.payer_customer.pk == customer.pk:
                tx = (
                    RentalTransaction.objects.select_related("rental_fee")
                    .filter(Q(rental_fee=fee) | Q(allocations__rental_fee=fee), payer_customer=customer)
                    .distinct()
                    .order_by("-created_at")
                    .first()
                )
        else:
            return Response(
                {"detail": "Provide payment_reference or fee_id."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not tx:
            return Response({"detail": "No rental payment was found for this fee."}, status=status.HTTP_404_NOT_FOUND)
        if tx.status in (
            RentalTransaction.STATUS_INITIATED,
            RentalTransaction.STATUS_PENDING,
            RentalTransaction.STATUS_EXPIRED,
        ):
            try:
                tx = payments.refresh_rental_transaction(tx, source="status")
            except MomoError as exc:
                payments.log_rental_payment(tx, "verification.error", str(exc), level="WARNING")
        return Response(_payment_response(tx, request))


class RentalPaymentCallbackView(APIView):
    permission_classes = [permissions.AllowAny]
    authentication_classes = []

    def post(self, request, reference_id=None):
        return self._handle(request, reference_id=reference_id)

    def put(self, request, reference_id=None):
        return self._handle(request, reference_id=reference_id)

    def _handle(self, request, reference_id=None):
        secret = str(
            getattr(settings, "RENTAL_MOMO_CALLBACK_SECRET", "")
            or getattr(settings, "MOMO_CALLBACK_SECRET", "")
            or ""
        )
        if secret:
            provided = (
                request.query_params.get("secret")
                or request.headers.get("X-Callback-Secret")
                or request.headers.get("X-Momo-Secret")
                or ""
            )
            import hmac

            if not hmac.compare_digest(secret, str(provided)):
                return Response({"detail": "Invalid callback secret."}, status=status.HTTP_403_FORBIDDEN)
        payload = request.data if isinstance(request.data, dict) else {}
        ref = str(
            reference_id
            or request.query_params.get("reference_id")
            or payload.get("referenceId")
            or payload.get("reference_id")
            or ""
        ).strip()
        tx = None
        if ref:
            try:
                UUID(ref)
                tx = RentalTransaction.objects.select_related("rental_fee").filter(momo_reference_id=ref).first()
            except (ValueError, TypeError):
                tx = None
            if not tx:
                tx = RentalTransaction.objects.select_related("rental_fee").filter(reference=ref).first()
        if not tx:
            return Response({"detail": "Unknown rental payment transaction."}, status=status.HTTP_404_NOT_FOUND)
        tx.callback_payload = {**(tx.callback_payload or {}), "latest": payload}
        tx.save(update_fields=["callback_payload", "updated_at"])
        payments.log_rental_payment(tx, "callback.received", "Rental MoMo callback received; verifying with MTN.", payload=payload)
        try:
            tx = payments.refresh_rental_transaction(tx, source="callback", force=True)
        except Exception as exc:
            logger_exc = str(exc)
            payments.log_rental_payment(tx, "callback.verification_error", logger_exc, level="ERROR")
        tx.refresh_from_db()
        fee_status = RentalFee.objects.filter(pk=tx.rental_fee_id).values_list("status", flat=True).first()
        return Response(
            {
                "status": "received",
                "payment_status": tx.status,
                "fee_status": fee_status,
            },
            status=status.HTTP_200_OK,
        )


class RentalRefundCreateView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        try:
            customer = _verified_customer(request)
            serializer = RentalRefundRequestSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            refund = services.request_rental_refund(
                customer,
                fee_id=serializer.validated_data["fee_id"],
                reason=serializer.validated_data["reason"],
                actor_user=request.user,
            )
            return Response(RentalRefundSerializer(refund).data, status=status.HTTP_201_CREATED)
        except services.RentalError as exc:
            return _error(exc)


class MyRentalRefundListView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        try:
            customer = _linked_customer(request)
        except services.RentalError as exc:
            return _error(exc)
        qs = RentalRefund.objects.select_related("rental_fee", "rental_fee__rental_property").filter(
            Q(requested_by=customer)
            | Q(rental_fee__tenant=customer)
            | Q(rental_fee__payable_by=RentalFee.PAYABLE_BY_LANDLORD, rental_fee__landlord__customer=customer)
        ).distinct().order_by("-created_at")
        return Response(RentalRefundSerializer(qs, many=True, context={"request": request}).data)


class RentalDisputeListCreateView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        try:
            customer = _linked_customer(request)
        except services.RentalError as exc:
            return _error(exc)
        qs = RentalDispute.objects.select_related(
            "rental_property", "landlord", "raised_by", "viewing_request", "rental_application", "refund", "incident"
        ).filter(Q(raised_by=customer) | Q(rental_property__landlord__customer=customer)).distinct().order_by("-created_at")
        return Response(RentalDisputeSerializer(qs, many=True, context={"request": request}).data)

    def post(self, request):
        try:
            customer = _verified_customer(request)
            serializer = RentalDisputeCreateSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            dispute = services.create_rental_dispute(
                customer,
                data=serializer.validated_data,
                actor_user=request.user,
            )
            return Response(RentalDisputeSerializer(dispute, context={"request": request}).data, status=status.HTTP_201_CREATED)
        except services.RentalError as exc:
            return _error(exc)


class LandlordProfileView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        try:
            customer = _verified_customer(request)
        except services.RentalError as exc:
            return _error(exc)
        profile = services.get_landlord_for_customer(customer)
        return Response(
            {
                "registered": bool(profile),
                "profile": LandlordProfileSerializer(profile, context={"request": request}).data if profile else None,
                "terms_version": getattr(settings, "RENTAL_LANDLORD_TERMS_VERSION", "2026-01"),
            }
        )

    def post(self, request):
        try:
            customer = _verified_customer(request)
            serializer = LandlordRegistrationSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            existing = services.get_landlord_for_customer(customer)
            profile = services.register_landlord(
                customer,
                data=serializer.validated_data,
                actor_user=request.user,
            )
            return Response(
                LandlordProfileSerializer(profile, context={"request": request}).data,
                status=status.HTTP_200_OK if existing else status.HTTP_201_CREATED,
            )
        except services.RentalError as exc:
            return _error(exc)


class LandlordDashboardView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        try:
            profile = _landlord_for_request(request)
            data = services.landlord_dashboard(profile)
            return Response(
                {
                    "landlord": LandlordProfileSerializer(profile, context={"request": request}).data,
                    "counts": data["counts"],
                    "response_history": data["response_history"],
                    "property_performance": data["property_performance"],
                    "settlement_ledgers": RentalSettlementLedgerSerializer(
                        RentalSettlementLedger.objects.select_related(
                            "rental_application", "landlord", "tenant", "rental_property"
                        )
                        .prefetch_related("adjustments", "settlements")
                        .filter(landlord=profile)
                        .order_by("-created_at"),
                        many=True,
                        context={"request": request},
                    ).data,
                }
            )
        except services.RentalError as exc:
            return _error(exc)


class LandlordPropertyListView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [JSONParser, MultiPartParser, FormParser]

    def get(self, request):
        try:
            profile = _landlord_for_request(request)
        except services.RentalError as exc:
            return _error(exc)
        qs = (
            RentalProperty.objects.filter(landlord=profile)
            .select_related("location", "landlord")
            .prefetch_related("photos")
            .order_by("-created_at")
        )
        return Response(LandlordPropertySerializer(qs, many=True, context={"request": request}).data)

    def post(self, request):
        try:
            profile = _landlord_for_request(request)
            serializer = RentalPropertyWriteSerializer(data=request.data, context={"request": request})
            serializer.is_valid(raise_exception=True)
            prop = services.create_rental_property(
                profile, data=serializer.validated_data, actor_user=request.user
            )
            fresh = _admin_property_qs().get(pk=prop.pk)
            return Response(LandlordPropertySerializer(fresh, context={"request": request}).data, status=status.HTTP_201_CREATED)
        except services.RentalError as exc:
            return _error(exc)


def _landlord_property_or_404(profile, pk):
    prop = (
        RentalProperty.objects.select_related("landlord", "location")
        .prefetch_related("photos")
        .filter(pk=pk, landlord=profile)
        .first()
    )
    if not prop:
        raise services.RentalError("Rental property not found.", code="property_not_found", status_code=404)
    return prop


class LandlordPropertyDetailView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [JSONParser, MultiPartParser, FormParser]

    def get(self, request, pk: int):
        try:
            profile = _landlord_for_request(request)
            prop = _landlord_property_or_404(profile, pk)
            return Response(LandlordPropertySerializer(prop, context={"request": request}).data)
        except services.RentalError as exc:
            return _error(exc)

    def patch(self, request, pk: int):
        try:
            profile = _landlord_for_request(request)
            prop = _landlord_property_or_404(profile, pk)
            serializer = RentalPropertyWriteSerializer(
                instance=prop, data=request.data, partial=True, context={"request": request}
            )
            serializer.is_valid(raise_exception=True)
            prop = services.update_rental_property(
                prop, data=serializer.validated_data, actor_user=request.user
            )
            fresh = _admin_property_qs().get(pk=prop.pk)
            return Response(LandlordPropertySerializer(fresh, context={"request": request}).data)
        except services.RentalError as exc:
            return _error(exc)

    def delete(self, request, pk: int):
        try:
            profile = _landlord_for_request(request)
            prop = _landlord_property_or_404(profile, pk)
            services.archive_rental_property(prop, actor_user=request.user)
            return Response(status=status.HTTP_204_NO_CONTENT)
        except services.RentalError as exc:
            return _error(exc)


class LandlordPropertySubmitView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk: int):
        try:
            profile = _landlord_for_request(request)
            prop = _landlord_property_or_404(profile, pk)
            prop = services.submit_rental_property(prop, actor_user=request.user)
            fresh = _admin_property_qs().get(pk=prop.pk)
            return Response(LandlordPropertySerializer(fresh, context={"request": request}).data)
        except services.RentalError as exc:
            return _error(exc)


class LandlordPropertyAvailabilityView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk: int):
        try:
            profile = _landlord_for_request(request)
            prop = _landlord_property_or_404(profile, pk)
            prop = services.set_rental_property_availability(
                prop,
                str(request.data.get("availability_status") or "").upper(),
                actor_user=request.user,
            )
            fresh = _admin_property_qs().get(pk=prop.pk)
            return Response(LandlordPropertySerializer(fresh, context={"request": request}).data)
        except services.RentalError as exc:
            return _error(exc)


class LandlordPropertyReportUnavailableView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk: int):
        try:
            profile = _landlord_for_request(request)
            incident = services.report_property_unavailable(
                profile,
                pk,
                note=str(request.data.get("note") or request.data.get("reason") or ""),
                viewing_reference=str(request.data.get("viewing_reference") or ""),
                actor_user=request.user,
            )
            return Response(
                {
                    "detail": "Property reported unavailable. ROOMZA recorded an incident for review and the property is now unavailable.",
                    "incident_id": incident.id,
                    "incident_type": incident.incident_type,
                },
                status=status.HTTP_201_CREATED,
            )
        except services.RentalError as exc:
            return _error(exc)


class LandlordPropertyPhotoUploadView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request, pk: int):
        try:
            profile = _landlord_for_request(request)
            prop = _landlord_property_or_404(profile, pk)
            files = (
                request.FILES.getlist("images")
                or request.FILES.getlist("photos")
                or request.FILES.getlist("image")
            )
            if not files:
                return Response({"detail": "Choose at least one property photograph."}, status=status.HTTP_400_BAD_REQUEST)
            created = []
            for index, file_obj in enumerate(files):
                photo = services.add_rental_property_photo(
                    prop,
                    image_file=file_obj,
                    content_type=getattr(file_obj, "content_type", ""),
                    caption=str(request.data.get("caption") or ""),
                    sort_order=prop.photos.count() + index,
                    actor_user=request.user,
                )
                created.append(photo)
            fresh = _landlord_property_or_404(profile, pk)
            return Response(
                {
                    "property": LandlordPropertySerializer(fresh, context={"request": request}).data,
                    "uploaded": RentalPropertyPhotoSerializer(created, many=True, context={"request": request}).data,
                },
                status=status.HTTP_201_CREATED,
            )
        except services.RentalError as exc:
            return _error(exc)


class LandlordPropertyPhotoDeleteView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def delete(self, request, pk: int, photo_id: int):
        try:
            profile = _landlord_for_request(request)
            prop = _landlord_property_or_404(profile, pk)
            services.delete_rental_property_photo(prop, photo_id, actor_user=request.user)
            return Response(status=status.HTTP_204_NO_CONTENT)
        except services.RentalError as exc:
            return _error(exc)


class LandlordFeesView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        try:
            profile = _landlord_for_request(request)
        except services.RentalError as exc:
            return _error(exc)
        qs = RentalFee.objects.select_related("rental_property", "landlord", "tenant").filter(landlord=profile).order_by("-created_at")
        status_filter = request.query_params.get("status")
        if status_filter and status_filter != "ALL":
            qs = qs.filter(status=status_filter)
        return Response(RentalFeeSerializer(qs, many=True, context={"request": request}).data)


class LandlordRefundsView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        try:
            profile = _landlord_for_request(request)
        except services.RentalError as exc:
            return _error(exc)
        qs = RentalRefund.objects.select_related("rental_fee", "rental_fee__rental_property").filter(
            rental_fee__landlord=profile
        ).order_by("-created_at")
        return Response(RentalRefundSerializer(qs, many=True, context={"request": request}).data)


class LandlordViewingsView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        try:
            profile = _landlord_for_request(request)
        except services.RentalError as exc:
            return _error(exc)
        services.expire_overdue_viewing_requests()
        qs = _viewing_qs().filter(rental_property__landlord=profile).order_by("-created_at")
        status_filter = request.query_params.get("status")
        if status_filter and status_filter != "ALL":
            qs = qs.filter(status=status_filter)
        return Response(RentalLandlordViewingRequestSerializer(qs, many=True, context={"request": request}).data)


class LandlordViewingRespondView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, reference: str):
        try:
            profile = _landlord_for_request(request)
            viewing, outcome = services.respond_to_viewing_request(
                reference,
                str(request.data.get("response") or "").upper(),
                channel="DASHBOARD",
                note=str(request.data.get("note") or ""),
                actor_user=request.user,
                actor_landlord=profile,
            )
            fresh = _viewing_qs().get(pk=viewing.pk)
            payload = {
                "outcome": outcome,
                "viewing_request": RentalLandlordViewingRequestSerializer(fresh, context={"request": request}).data,
            }
            if outcome in ("expired", "expired_late"):
                notification_failed = notifications.landlord_notification_failed(fresh)
                payload["detail"] = (
                    "The confirmation prompt could not be confirmed as delivered, so this request expired without a "
                    "missed-response penalty. Late responses cannot approve an expired request."
                    if notification_failed
                    else (
                        "The five-minute response window expired. Late responses cannot approve an expired request; "
                        "the missed response was recorded."
                    )
                )
                return Response(payload, status=status.HTTP_409_CONFLICT)
            return Response(payload)
        except services.RentalError as exc:
            return _error(exc)


class LandlordApplicationsView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        try:
            profile = _landlord_for_request(request)
        except services.RentalError as exc:
            return _error(exc)
        qs = _application_qs().filter(rental_property__landlord=profile).order_by("-created_at")
        status_filter = request.query_params.get("status")
        if status_filter and status_filter != "ALL":
            qs = qs.filter(status=status_filter)
        return Response(RentalApplicationSerializer(qs, many=True, context={"request": request}).data)


class LandlordApplicationConfirmCompletionView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk: int):
        try:
            customer = _verified_customer(request)
            application = services.confirm_rental_completion(
                pk,
                role="LANDLORD",
                customer=customer,
                actor_user=request.user,
                evidence_note=str(request.data.get("note") or ""),
            )
            fresh = _application_qs().get(pk=application.pk)
            return Response(RentalApplicationSerializer(fresh, context={"request": request}).data)
        except services.RentalError as exc:
            return _error(exc)


class LandlordApplicationCancelView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk: int):
        try:
            customer = _verified_customer(request)
            application = services.cancel_rental_application(
                pk,
                actor_role="LANDLORD",
                customer=customer,
                reason=str(request.data.get("reason") or ""),
                actor_user=request.user,
            )
            fresh = _application_qs().get(pk=application.pk)
            return Response(RentalApplicationSerializer(fresh, context={"request": request}).data)
        except services.RentalError as exc:
            return _error(exc)


class LandlordSettlementsView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        try:
            profile = _landlord_for_request(request)
        except services.RentalError as exc:
            return _error(exc)
        qs = LandlordSettlement.objects.select_related(
            "landlord", "rental_property", "rental_fee", "ledger", "ledger__rental_application"
        ).filter(landlord=profile).order_by("-created_at")
        return Response(LandlordSettlementSerializer(qs, many=True, context={"request": request}).data)


class LandlordLedgerListView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        try:
            profile = _landlord_for_request(request)
        except services.RentalError as exc:
            return _error(exc)
        qs = (
            RentalSettlementLedger.objects.select_related(
                "rental_application", "viewing_request", "tenant", "landlord", "rental_property"
            )
            .prefetch_related("adjustments", "settlements")
            .filter(landlord=profile)
            .order_by("-created_at")
        )
        return Response(RentalSettlementLedgerSerializer(qs, many=True, context={"request": request}).data)


class AdminRentalOverviewView(APIView):
    permission_classes = [permissions.IsAdminUser]

    def get(self, request):
        services.expire_overdue_viewing_requests()
        return Response(services.admin_rental_overview())


class AdminRentalPropertyListView(APIView):
    permission_classes = [permissions.IsAdminUser]

    def get(self, request):
        qs = _admin_property_qs()
        params = request.query_params
        moderation = params.get("moderation_status")
        if moderation and moderation != "ALL":
            qs = qs.filter(moderation_status=moderation)
        availability = params.get("availability_status")
        if availability and availability != "ALL":
            qs = qs.filter(availability_status=availability)
        landlord_id = params.get("landlord")
        if landlord_id and str(landlord_id).isdigit():
            qs = qs.filter(landlord_id=int(landlord_id))
        search = str(params.get("search") or "").strip()
        if search:
            qs = qs.filter(
                Q(title__icontains=search)
                | Q(town__icontains=search)
                | Q(neighbourhood__icontains=search)
                | Q(landlord__business_name__icontains=search)
                | Q(landlord__customer__full_name__icontains=search)
                | Q(slug__icontains=search)
            )
        return Response(RentalAdminPropertySerializer(qs, many=True, context={"request": request}).data)


class AdminRentalPropertyDetailView(APIView):
    permission_classes = [permissions.IsAdminUser]

    def get(self, request, pk: int):
        prop = _admin_property_qs().filter(pk=pk).first()
        if not prop:
            return Response({"detail": "Rental property not found."}, status=status.HTTP_404_NOT_FOUND)
        return Response(RentalAdminPropertySerializer(prop, context={"request": request}).data)

    def patch(self, request, pk: int):
        prop = _admin_property_qs().filter(pk=pk).first()
        if not prop:
            return Response({"detail": "Rental property not found."}, status=status.HTTP_404_NOT_FOUND)
        try:
            serializer = RentalAdminPropertyWriteSerializer(
                instance=prop, data=request.data, partial=True, context={"request": request}
            )
            serializer.is_valid(raise_exception=True)
            data = dict(serializer.validated_data)
            availability = data.pop("availability_status", None)
            prop = services.update_rental_property(prop, data=data, actor_user=request.user, admin=True)
            if availability:
                with transaction.atomic():
                    locked = RentalProperty.objects.select_for_update().get(pk=prop.pk)
                    locked.availability_status = availability
                    locked.save(update_fields=["availability_status", "updated_at"])
                    log_rental_audit(
                        "property.admin_availability_updated",
                        actor=request.user,
                        object_type="RentalProperty",
                        object_id=locked.pk,
                        message=f"Administrator set availability to {availability}.",
                        payload={"availability_status": availability},
                    )
                    prop = locked
            fresh = _admin_property_qs().get(pk=prop.pk)
            return Response(RentalAdminPropertySerializer(fresh, context={"request": request}).data)
        except services.RentalError as exc:
            return _error(exc)


class AdminApproveRentalPropertyView(APIView):
    permission_classes = [permissions.IsAdminUser]

    def post(self, request, pk: int):
        try:
            featured = request.data.get("featured")
            prop = services.approve_rental_property(
                pk,
                admin_user=request.user,
                note=str(request.data.get("note") or ""),
                featured=featured if featured is not None else None,
            )
            fresh = _admin_property_qs().get(pk=prop.pk)
            return Response(
                {"property": RentalAdminPropertySerializer(fresh, context={"request": request}).data}
            )
        except services.RentalError as exc:
            return _error(exc)


class AdminRejectRentalPropertyView(APIView):
    permission_classes = [permissions.IsAdminUser]

    def post(self, request, pk: int):
        try:
            prop = services.reject_rental_property(
                pk, admin_user=request.user, reason=str(request.data.get("reason") or "")
            )
            fresh = _admin_property_qs().get(pk=prop.pk)
            return Response(RentalAdminPropertySerializer(fresh, context={"request": request}).data)
        except services.RentalError as exc:
            return _error(exc)


class AdminRequestRentalEvidenceView(APIView):
    permission_classes = [permissions.IsAdminUser]

    def post(self, request, pk: int):
        try:
            prop = services.request_property_evidence(
                pk, admin_user=request.user, note=str(request.data.get("note") or request.data.get("reason") or "")
            )
            fresh = _admin_property_qs().get(pk=prop.pk)
            return Response(RentalAdminPropertySerializer(fresh, context={"request": request}).data)
        except services.RentalError as exc:
            return _error(exc)


class AdminLandlordListView(APIView):
    permission_classes = [permissions.IsAdminUser]

    def get(self, request):
        qs = LandlordProfile.objects.select_related("customer").order_by("-created_at")
        status_filter = request.query_params.get("status")
        if status_filter and status_filter != "ALL":
            qs = qs.filter(status=status_filter)
        search = str(request.query_params.get("search") or "").strip()
        if search:
            qs = qs.filter(
                Q(business_name__icontains=search)
                | Q(customer__full_name__icontains=search)
                | Q(customer__email__icontains=search)
                | Q(contact_phone__icontains=search)
            )
        return Response(LandlordProfileSerializer(qs, many=True, context={"request": request}).data)


class AdminLandlordDetailView(APIView):
    permission_classes = [permissions.IsAdminUser]

    def get(self, request, pk: int):
        landlord = LandlordProfile.objects.select_related("customer").filter(pk=pk).first()
        if not landlord:
            return Response({"detail": "Landlord not found."}, status=status.HTTP_404_NOT_FOUND)
        incidents = LandlordIncident.objects.select_related(
            "landlord", "landlord__customer", "rental_property", "viewing_request", "penalty_rule"
        ).filter(landlord=landlord)[:30]
        settlements = LandlordSettlement.objects.select_related("landlord", "rental_property", "rental_fee").filter(
            landlord=landlord
        )[:30]
        return Response(
            {
                "landlord": LandlordProfileSerializer(landlord, context={"request": request}).data,
                "incidents": LandlordIncidentSerializer(incidents, many=True).data,
                "settlements": LandlordSettlementSerializer(settlements, many=True).data,
            }
        )


class AdminVerifyLandlordView(APIView):
    permission_classes = [permissions.IsAdminUser]

    def post(self, request, pk: int):
        try:
            landlord = services.verify_landlord(pk, admin_user=request.user, note=str(request.data.get("note") or ""))
            return Response(LandlordProfileSerializer(landlord, context={"request": request}).data)
        except services.RentalError as exc:
            return _error(exc)


class AdminSuspendLandlordView(APIView):
    permission_classes = [permissions.IsAdminUser]

    def post(self, request, pk: int):
        try:
            landlord = services.suspend_landlord(pk, admin_user=request.user, reason=str(request.data.get("reason") or ""))
            return Response(LandlordProfileSerializer(landlord, context={"request": request}).data)
        except services.RentalError as exc:
            return _error(exc)


class AdminReinstateLandlordView(APIView):
    permission_classes = [permissions.IsAdminUser]

    def post(self, request, pk: int):
        try:
            landlord = services.reinstate_landlord(pk, admin_user=request.user, note=str(request.data.get("note") or ""))
            return Response(LandlordProfileSerializer(landlord, context={"request": request}).data)
        except services.RentalError as exc:
            return _error(exc)


class AdminRentalViewingListView(APIView):
    permission_classes = [permissions.IsAdminUser]

    def get(self, request):
        services.expire_overdue_viewing_requests()
        qs = _viewing_qs().order_by("-created_at")
        status_filter = request.query_params.get("status")
        if status_filter and status_filter != "ALL":
            qs = qs.filter(status=status_filter)
        landlord_id = request.query_params.get("landlord")
        if landlord_id and str(landlord_id).isdigit():
            qs = qs.filter(rental_property__landlord_id=int(landlord_id))
        search = str(request.query_params.get("search") or "").strip()
        if search:
            qs = qs.filter(
                Q(reference__icontains=search)
                | Q(tenant__full_name__icontains=search)
                | Q(rental_property__title__icontains=search)
            )
        return Response(RentalAdminViewingRequestSerializer(qs, many=True, context={"request": request}).data)


class AdminExpireViewingsView(APIView):
    permission_classes = [permissions.IsAdminUser]

    def post(self, request):
        count = services.expire_overdue_viewing_requests()
        return Response({"expired": count})


class AdminRentalFeeRuleViewSet(viewsets.ModelViewSet):
    permission_classes = [permissions.IsAdminUser]
    serializer_class = RentalFeeRuleSerializer
    queryset = RentalFeeRule.objects.select_related("property", "landlord").all()


class AdminRentalPenaltyRuleViewSet(viewsets.ModelViewSet):
    permission_classes = [permissions.IsAdminUser]
    serializer_class = RentalPenaltyRuleSerializer
    queryset = RentalPenaltyRule.objects.all()


class AdminRentalFeeListView(APIView):
    permission_classes = [permissions.IsAdminUser]

    def get(self, request):
        qs = RentalFee.objects.select_related(
            "rental_property", "landlord", "tenant", "rental_application", "viewing_request"
        ).order_by("-created_at")
        params = request.query_params
        status_filter = params.get("status")
        if status_filter and status_filter != "ALL":
            qs = qs.filter(status=status_filter)
        fee_type = params.get("fee_type")
        if fee_type and fee_type != "ALL":
            qs = qs.filter(fee_type=fee_type)
        payable_by = params.get("payable_by")
        if payable_by and payable_by != "ALL":
            qs = qs.filter(payable_by=payable_by)
        landlord_id = params.get("landlord")
        if landlord_id and str(landlord_id).isdigit():
            qs = qs.filter(landlord_id=int(landlord_id))
        if params.get("outstanding") in ("true", "1", "yes"):
            qs = qs.filter(status=RentalFee.STATUS_PAYABLE)
        return Response(RentalFeeSerializer(qs, many=True, context={"request": request}).data)


class AdminWaiveRentalFeeView(APIView):
    permission_classes = [permissions.IsAdminUser]

    def post(self, request, pk: int):
        with transaction.atomic():
            fee = RentalFee.objects.select_for_update().select_related("rental_property", "landlord", "tenant").filter(pk=pk).first()
            if not fee:
                return Response({"detail": "Rental fee not found."}, status=status.HTTP_404_NOT_FOUND)
            if fee.status in (RentalFee.STATUS_PAID, RentalFee.STATUS_REFUNDED):
                return Response(
                    {"detail": "Paid or refunded fees cannot be waived; use the refund workflow instead."},
                    status=status.HTTP_409_CONFLICT,
                )
            if fee.status == RentalFee.STATUS_WAIVED:
                return Response(RentalFeeSerializer(fee, context={"request": request}).data)
            previous = fee.status
            fee.status = RentalFee.STATUS_WAIVED
            fee.waived_at = timezone.now()
            fee.waived_by = request.user
            note = str(request.data.get("note") or "").strip()
            if note:
                fee.description = f"{fee.description}\nWaived: {note[:1000]}".strip()
            fee.save(update_fields=["status", "waived_at", "waived_by", "description", "updated_at"])
            log_rental_audit(
                "fee.waived",
                actor=request.user,
                object_type="RentalFee",
                object_id=fee.pk,
                message=f"Rental fee #{fee.pk} waived by admin.",
                payload={"previous_status": previous, "note": note[:1000]},
            )
            if fee.viewing_request_id:
                services.unlock_waived_viewing_if_ready(
                    fee.viewing_request_id, actor_user=request.user
                )
        return Response(RentalFeeSerializer(fee, context={"request": request}).data)


class AdminRentalTransactionListView(APIView):
    permission_classes = [permissions.IsAdminUser]

    def get(self, request):
        qs = RentalTransaction.objects.select_related(
            "payer_customer", "rental_fee", "rental_fee__rental_property"
        ).prefetch_related("logs").order_by("-created_at")
        params = request.query_params
        status_filter = params.get("status")
        if status_filter and status_filter != "ALL":
            qs = qs.filter(status=status_filter)
        purpose = params.get("purpose")
        if purpose and purpose != "ALL":
            qs = qs.filter(purpose=purpose)
        if params.get("flagged") in ("true", "1", "yes"):
            qs = qs.filter(flagged_for_review=True)
        return Response(RentalAdminTransactionSerializer(qs, many=True, context={"request": request}).data)


class AdminRentalTransactionRefreshView(APIView):
    permission_classes = [permissions.IsAdminUser]

    def post(self, request, pk: int):
        tx = RentalTransaction.objects.select_related("rental_fee", "payer_customer", "rental_fee__rental_property").filter(pk=pk).first()
        if not tx:
            return Response({"detail": "Rental transaction not found."}, status=status.HTTP_404_NOT_FOUND)
        try:
            tx = payments.refresh_rental_transaction(tx, source="admin", force=True)
        except MomoError as exc:
            payments.log_rental_payment(tx, "verification.error", str(exc), level="WARNING")
        tx = RentalTransaction.objects.select_related("rental_fee", "payer_customer", "rental_fee__rental_property").get(pk=tx.pk)
        return Response(RentalAdminTransactionSerializer(tx, context={"request": request}).data)


class AdminRentalRefundListView(APIView):
    permission_classes = [permissions.IsAdminUser]

    def get(self, request):
        qs = RentalRefund.objects.select_related(
            "rental_fee", "rental_fee__rental_property", "requested_by", "reviewed_by", "processed_by"
        ).order_by("-created_at")
        status_filter = request.query_params.get("status")
        if status_filter and status_filter != "ALL":
            qs = qs.filter(status=status_filter)
        return Response(RentalRefundSerializer(qs, many=True, context={"request": request}).data)


class AdminRentalRefundDecideView(APIView):
    permission_classes = [permissions.IsAdminUser]

    def post(self, request, pk: int):
        try:
            refund = services.review_rental_refund(
                pk,
                admin_user=request.user,
                decision=str(request.data.get("decision") or ""),
                approved_amount=request.data.get("approved_amount"),
                note=str(request.data.get("note") or ""),
            )
            return Response(RentalRefundSerializer(refund, context={"request": request}).data)
        except services.RentalError as exc:
            return _error(exc)


class AdminRentalRefundCompleteView(APIView):
    permission_classes = [permissions.IsAdminUser]

    def post(self, request, pk: int):
        try:
            refund = services.complete_rental_refund(
                pk,
                admin_user=request.user,
                manual_reference=str(request.data.get("manual_reference") or ""),
                provider_reference=str(request.data.get("provider_reference") or ""),
                note=str(request.data.get("note") or ""),
            )
            return Response(RentalRefundSerializer(refund, context={"request": request}).data)
        except services.RentalError as exc:
            return _error(exc)


class AdminRentalSettlementListView(APIView):
    permission_classes = [permissions.IsAdminUser]

    def get(self, request):
        qs = LandlordSettlement.objects.select_related(
            "landlord",
            "landlord__customer",
            "rental_property",
            "rental_fee",
            "ledger",
            "ledger__rental_application",
            "created_by",
            "approved_by",
            "processed_by",
        ).order_by("-created_at")
        status_filter = request.query_params.get("status")
        if status_filter and status_filter != "ALL":
            qs = qs.filter(status=status_filter)
        landlord_id = request.query_params.get("landlord")
        if landlord_id and str(landlord_id).isdigit():
            qs = qs.filter(landlord_id=int(landlord_id))
        return Response(LandlordSettlementSerializer(qs, many=True, context={"request": request}).data)

    def post(self, request):
        try:
            serializer = LandlordSettlementCreateSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            settlement = services.create_landlord_settlement(request.user, data=serializer.validated_data)
            return Response(LandlordSettlementSerializer(settlement, context={"request": request}).data, status=status.HTTP_201_CREATED)
        except services.RentalError as exc:
            return _error(exc)


class AdminRentalSettlementStatusView(APIView):
    permission_classes = [permissions.IsAdminUser]

    def post(self, request, pk: int):
        try:
            settlement = services.update_landlord_settlement(
                pk,
                admin_user=request.user,
                status=str(request.data.get("status") or ""),
                manual_reference=str(request.data.get("manual_reference") or ""),
                note=str(request.data.get("note") or ""),
            )
            return Response(LandlordSettlementSerializer(settlement, context={"request": request}).data)
        except services.RentalError as exc:
            return _error(exc)


class AdminRentalIncidentListView(APIView):
    permission_classes = [permissions.IsAdminUser]

    def get(self, request):
        qs = LandlordIncident.objects.select_related(
            "landlord", "landlord__customer", "rental_property", "viewing_request", "penalty_rule", "resolved_by"
        ).order_by("-created_at")
        params = request.query_params
        status_filter = params.get("status")
        if status_filter and status_filter != "ALL":
            qs = qs.filter(status=status_filter)
        incident_type = params.get("incident_type")
        if incident_type and incident_type != "ALL":
            qs = qs.filter(incident_type=incident_type)
        landlord_id = params.get("landlord")
        if landlord_id and str(landlord_id).isdigit():
            qs = qs.filter(landlord_id=int(landlord_id))
        return Response(LandlordIncidentSerializer(qs, many=True, context={"request": request}).data)


class AdminRentalIncidentReviewView(APIView):
    permission_classes = [permissions.IsAdminUser]

    def post(self, request, pk: int):
        try:
            incident = services.review_landlord_incident(
                pk,
                admin_user=request.user,
                decision=str(request.data.get("decision") or ""),
                rule_id=request.data.get("rule_id"),
                penalty_amount=request.data.get("penalty_amount"),
                note=str(request.data.get("note") or ""),
                contract_confirmation=str(request.data.get("contract_confirmation") or "").lower()
                in ("1", "true", "yes", "on")
                or request.data.get("contract_confirmation") is True,
            )
            return Response(LandlordIncidentSerializer(incident, context={"request": request}).data)
        except services.RentalError as exc:
            return _error(exc)


class AdminRentalDisputeListView(APIView):
    permission_classes = [permissions.IsAdminUser]

    def get(self, request):
        qs = RentalDispute.objects.select_related(
            "rental_property",
            "landlord",
            "raised_by",
            "viewing_request",
            "rental_application",
            "refund",
            "incident",
            "resolved_by",
        ).order_by("-created_at")
        params = request.query_params
        status_filter = params.get("status")
        if status_filter and status_filter != "ALL":
            qs = qs.filter(status=status_filter)
        category = params.get("category")
        if category and category != "ALL":
            qs = qs.filter(category=category)
        return Response(RentalDisputeSerializer(qs, many=True, context={"request": request}).data)


class AdminRentalDisputeResolveView(APIView):
    permission_classes = [permissions.IsAdminUser]

    def post(self, request, pk: int):
        try:
            dispute = services.resolve_rental_dispute(
                pk,
                admin_user=request.user,
                decision=str(request.data.get("decision") or ""),
                note=str(request.data.get("note") or ""),
                refund_id=request.data.get("refund_id"),
                incident_id=request.data.get("incident_id"),
            )
            return Response(RentalDisputeSerializer(dispute, context={"request": request}).data)
        except services.RentalError as exc:
            return _error(exc)


class AdminRentalLedgerListView(APIView):
    permission_classes = [permissions.IsAdminUser]

    def get(self, request):
        qs = (
            RentalSettlementLedger.objects.select_related(
                "rental_application", "viewing_request", "tenant", "landlord", "rental_property"
            )
            .prefetch_related("adjustments", "settlements")
            .order_by("-created_at")
        )
        params = request.query_params
        status_filter = params.get("status")
        if status_filter and status_filter != "ALL":
            qs = qs.filter(status=status_filter)
        landlord_id = params.get("landlord")
        if landlord_id and str(landlord_id).isdigit():
            qs = qs.filter(landlord_id=int(landlord_id))
        return Response(RentalSettlementLedgerSerializer(qs, many=True, context={"request": request}).data)


class AdminRentalLedgerAdjustmentCreateView(APIView):
    permission_classes = [permissions.IsAdminUser]

    def post(self, request, pk: int):
        try:
            serializer = RentalLedgerAdjustmentCreateSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            adjustment = services.create_ledger_adjustment(
                pk,
                admin_user=request.user,
                direction=serializer.validated_data["direction"],
                kind=serializer.validated_data["kind"],
                amount=serializer.validated_data["amount"],
                reason=serializer.validated_data["reason"],
                reference=serializer.validated_data.get("reference", ""),
            )
            ledger = (
                RentalSettlementLedger.objects.select_related(
                    "rental_application", "viewing_request", "tenant", "landlord", "rental_property"
                )
                .prefetch_related("adjustments", "settlements")
                .get(pk=adjustment.ledger_id)
            )
            return Response(
                {
                    "adjustment": RentalLedgerAdjustmentSerializer(adjustment, context={"request": request}).data,
                    "ledger": RentalSettlementLedgerSerializer(ledger, context={"request": request}).data,
                },
                status=status.HTTP_201_CREATED,
            )
        except services.RentalError as exc:
            return _error(exc)


class AdminRentalRevenueView(APIView):
    permission_classes = [permissions.IsAdminUser]

    def get(self, request):
        return Response(services.rental_revenue_report())


class AdminRentalAuditListView(APIView):
    permission_classes = [permissions.IsAdminUser]

    def get(self, request):
        qs = RentalAuditLog.objects.select_related("actor").order_by("-created_at")
        params = request.query_params
        action_prefix = params.get("action")
        if action_prefix:
            qs = qs.filter(action__startswith=action_prefix)
        object_type = params.get("object_type")
        if object_type:
            qs = qs.filter(object_type=object_type)
        limit = min(max(int(params.get("limit") or 100), 1), 500)
        rows = []
        for log in qs[:limit]:
            rows.append(
                {
                    "id": log.id,
                    "actor": log.actor_id,
                    "actor_username": log.actor.username if log.actor_id else "",
                    "action": log.action,
                    "object_type": log.object_type,
                    "object_id": log.object_id,
                    "message": log.message,
                    "payload": log.payload,
                    "created_at": log.created_at,
                }
            )
        return Response(rows)
