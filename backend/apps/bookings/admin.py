from django.contrib import admin
from .models import AvailabilityBlock, Booking, Customer


@admin.register(Customer)
class CustomerAdmin(admin.ModelAdmin):
    list_display = ("full_name", "email", "phone", "created_at")


@admin.register(AvailabilityBlock)
class AvailabilityBlockAdmin(admin.ModelAdmin):
    list_display = ("property", "start_datetime", "end_datetime", "reason")


@admin.register(Booking)
class BookingAdmin(admin.ModelAdmin):
    list_display = ("reference", "property", "customer", "booking_type", "total_price", "status", "start_datetime")
    list_filter = ("status", "booking_type", "property")
    search_fields = ("reference", "customer__full_name", "customer__email", "customer__phone")
