from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import (
    AdminRegistrationViewSet,
    IdentityWebhookView,
    RegistrationLoginView,
    RegistrationSessionPublicView,
    RegistrationSubmitView,
)

router = DefaultRouter()
router.register("admin/identity/registrations", AdminRegistrationViewSet, basename="admin-identity-registrations")

urlpatterns = [
    path("identity/registration/<str:token>/", RegistrationSessionPublicView.as_view(), name="identity-registration-session"),
    path("identity/registration/<str:token>/submit/", RegistrationSubmitView.as_view(), name="identity-registration-submit"),
    path("identity/registration/<str:token>/login/", RegistrationLoginView.as_view(), name="identity-registration-login"),
    path("identity/webhook/<str:provider>/", IdentityWebhookView.as_view(), name="identity-webhook"),
    path("", include(router.urls)),
]
