from django.contrib.auth import get_user_model
from rest_framework import permissions, status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from rest_framework_simplejwt.views import TokenObtainPairView

from apps.identity.services import RegistrationError, public_session_payload, register_customer_account

from .services import (
    CustomerAccountError,
    authenticate_customer,
    authenticate_customer_with_email_code,
    customer_auth_payload,
    customer_payload,
    get_customer_for_user,
    request_customer_email_code,
)

User = get_user_model()


class AdminTokenObtainPairSerializer(TokenObtainPairSerializer):
    def validate(self, attrs):
        data = super().validate(attrs)
        if not (self.user.is_staff or self.user.is_superuser):
            raise permissions.PermissionDenied("Administrator access required.")
        data["user"] = {
            "id": self.user.id,
            "username": self.user.username,
            "email": self.user.email,
            "full_name": f"{self.user.first_name} {self.user.last_name}".strip() or self.user.username,
            "is_staff": self.user.is_staff,
            "is_superuser": self.user.is_superuser,
        }
        return data


class AdminTokenObtainPairView(TokenObtainPairView):
    serializer_class = AdminTokenObtainPairSerializer


class AdminProfileView(APIView):
    permission_classes = [permissions.IsAdminUser]

    def get(self, request):
        user = request.user
        return Response(
            {
                "id": user.id,
                "username": user.username,
                "email": user.email,
                "full_name": f"{user.first_name} {user.last_name}".strip() or user.username,
                "is_staff": user.is_staff,
                "is_superuser": user.is_superuser,
            },
            status=status.HTTP_200_OK,
        )


class CustomerRegisterView(APIView):
    permission_classes = [permissions.AllowAny]
    parser_classes = [MultiPartParser, FormParser]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "customer_auth"

    def post(self, request):
        try:
            session = register_customer_account(data=request.data, files=request.FILES)
            customer = session.customer
            if not customer or not customer.user_id:
                raise CustomerAccountError(
                    "Your account could not be created. Please try again.",
                    code="account_not_linked",
                    status_code=500,
                )
            payload = customer_auth_payload(customer)
        except (RegistrationError, CustomerAccountError) as exc:
            return Response({"detail": str(exc), "code": exc.code}, status=exc.status_code)
        except Exception:
            return Response(
                {"detail": "Could not create your account right now. Please try again."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        payload["registration"] = public_session_payload(session)
        return Response(payload, status=status.HTTP_201_CREATED)


class CustomerLoginView(APIView):
    permission_classes = [permissions.AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "customer_auth"

    def post(self, request):
        try:
            customer = authenticate_customer(
                str(request.data.get("identifier") or ""),
                str(request.data.get("password") or ""),
            )
            payload = customer_auth_payload(customer)
        except CustomerAccountError as exc:
            return Response({"detail": str(exc), "code": exc.code}, status=exc.status_code)
        return Response(payload, status=status.HTTP_200_OK)


def _client_ip(request) -> str | None:
    forwarded = str(request.META.get("HTTP_X_FORWARDED_FOR") or "").split(",")[0].strip()
    return forwarded or request.META.get("REMOTE_ADDR") or None


class CustomerEmailCodeRequestView(APIView):
    permission_classes = [permissions.AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "customer_auth"

    def post(self, request):
        try:
            payload = request_customer_email_code(
                request.data.get("email"),
                requested_ip=_client_ip(request),
            )
        except CustomerAccountError as exc:
            return Response({"detail": str(exc), "code": exc.code}, status=exc.status_code)
        return Response(payload, status=status.HTTP_200_OK)


class CustomerEmailCodeVerifyView(APIView):
    permission_classes = [permissions.AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "customer_auth"

    def post(self, request):
        try:
            customer = authenticate_customer_with_email_code(
                request.data.get("email"),
                request.data.get("code"),
            )
            payload = customer_auth_payload(customer)
        except CustomerAccountError as exc:
            return Response({"detail": str(exc), "code": exc.code}, status=exc.status_code)
        return Response(payload, status=status.HTTP_200_OK)


class CustomerProfileView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        customer = get_customer_for_user(request.user)
        if not customer:
            return Response(
                {
                    "detail": "No ROOMZA customer account is linked to these login details.",
                    "code": "customer_account_required",
                },
                status=status.HTTP_403_FORBIDDEN,
            )
        return Response(customer_payload(customer), status=status.HTTP_200_OK)
