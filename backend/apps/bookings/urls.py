from django.urls import include, path
from rest_framework.routers import DefaultRouter
from .views import (
    AdminAvailabilityBlockViewSet,
    AdminBookingViewSet,
    AdminCustomerViewSet,
    AdminOverviewView,
    BookingLookupView,
    CreateBookingView,
    PropertyAvailabilityView,
)

router = DefaultRouter()
router.register("admin/bookings", AdminBookingViewSet, basename="admin-bookings")
router.register("admin/availability-blocks", AdminAvailabilityBlockViewSet, basename="admin-availability-blocks")
router.register("admin/customers", AdminCustomerViewSet, basename="admin-customers")

urlpatterns = [
    path("properties/<slug:slug>/availability/", PropertyAvailabilityView.as_view(), name="property-availability"),
    path("bookings/", CreateBookingView.as_view(), name="create-booking"),
    path("bookings/lookup/", BookingLookupView.as_view(), name="booking-lookup"),
    path("admin/overview/", AdminOverviewView.as_view(), name="admin-overview"),
    path("", include(router.urls)),
]
