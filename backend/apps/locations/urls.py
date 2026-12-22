from django.urls import include, path
from rest_framework.routers import DefaultRouter
from .views import AdminLocationViewSet, PublicLocationViewSet

router = DefaultRouter()
router.register("locations", PublicLocationViewSet, basename="public-locations")
router.register("admin/locations", AdminLocationViewSet, basename="admin-locations")

urlpatterns = [
    path("", include(router.urls)),
]
