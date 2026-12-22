from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import (
    AdminPaymentViewSet,
    MomoCallbackView,
    MomoInitiateView,
    MomoStatusView,
)

router = DefaultRouter()
router.register("admin/payments", AdminPaymentViewSet, basename="admin-payments")

urlpatterns = [
    path("payments/momo/initiate/", MomoInitiateView.as_view(), name="momo-initiate"),
    path("payments/momo/status/", MomoStatusView.as_view(), name="momo-status"),
    path("payments/momo/callback/", MomoCallbackView.as_view(), name="momo-callback"),
    path("payments/momo/callback/<str:reference_id>/", MomoCallbackView.as_view(), name="momo-callback-ref"),
    path("", include(router.urls)),
]
