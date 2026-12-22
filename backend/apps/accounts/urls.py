from django.urls import path
from rest_framework_simplejwt.views import TokenRefreshView
from .views import (
    AdminProfileView,
    AdminTokenObtainPairView,
    CustomerEmailCodeRequestView,
    CustomerEmailCodeVerifyView,
    CustomerLoginView,
    CustomerProfileView,
    CustomerRegisterView,
)

urlpatterns = [
    path("login/", AdminTokenObtainPairView.as_view(), name="admin-login"),
    path("refresh/", TokenRefreshView.as_view(), name="token-refresh"),
    path("me/", AdminProfileView.as_view(), name="admin-me"),
    path("customer/register/", CustomerRegisterView.as_view(), name="customer-register"),
    path("customer/login/", CustomerLoginView.as_view(), name="customer-login"),
    path(
        "customer/email/request-code/",
        CustomerEmailCodeRequestView.as_view(),
        name="customer-email-request-code",
    ),
    path(
        "customer/email/verify-code/",
        CustomerEmailCodeVerifyView.as_view(),
        name="customer-email-verify-code",
    ),
    path("customer/me/", CustomerProfileView.as_view(), name="customer-me"),
]
