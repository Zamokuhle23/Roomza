from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import (
    AdminConversationViewSet,
    AdminEscalationViewSet,
    AdminWhatsAppStatsView,
    WhatsAppWebhookView,
)

router = DefaultRouter()
router.register("admin/whatsapp/conversations", AdminConversationViewSet, basename="admin-whatsapp-conversations")
router.register("admin/whatsapp/escalations", AdminEscalationViewSet, basename="admin-whatsapp-escalations")

urlpatterns = [
    path("whatsapp/webhook/", WhatsAppWebhookView.as_view(), name="whatsapp-webhook"),
    path("admin/whatsapp/stats/", AdminWhatsAppStatsView.as_view(), name="admin-whatsapp-stats"),
    path("", include(router.urls)),
]
