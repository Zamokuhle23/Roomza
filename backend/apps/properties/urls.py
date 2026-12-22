from django.urls import include, path
from rest_framework.routers import DefaultRouter
from .views import AdminPropertyViewSet, PublicPropertyViewSet

router = DefaultRouter()
router.register("properties", PublicPropertyViewSet, basename="public-properties")
router.register("admin/properties", AdminPropertyViewSet, basename="admin-properties")

urlpatterns = [
    path("", include(router.urls)),
]
