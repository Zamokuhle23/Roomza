from django.contrib import admin

from .models import (
    LandlordIncident,
    LandlordProfile,
    LandlordSettlement,
    RentalApplication,
    RentalAuditLog,
    RentalDispute,
    RentalFee,
    RentalFeeRule,
    RentalPenaltyRule,
    RentalProperty,
    RentalPropertyPhoto,
    RentalRefund,
    RentalTransaction,
    ViewingAppointment,
    ViewingRequest,
)


@admin.register(LandlordProfile)
class LandlordProfileAdmin(admin.ModelAdmin):
    list_display = ("business_name", "customer", "status", "reliability_score", "created_at")
    list_filter = ("status",)
    search_fields = ("business_name", "customer__full_name", "customer__email", "contact_phone")


@admin.register(RentalProperty)
class RentalPropertyAdmin(admin.ModelAdmin):
    list_display = ("title", "landlord", "location", "monthly_rent", "moderation_status", "availability_status")
    list_filter = ("moderation_status", "availability_status", "property_type", "furnished", "featured")
    search_fields = ("title", "town", "neighbourhood", "location__name")


admin.site.register(RentalPropertyPhoto)
admin.site.register(RentalFeeRule)
admin.site.register(RentalFee)
admin.site.register(ViewingRequest)
admin.site.register(ViewingAppointment)
admin.site.register(RentalApplication)
admin.site.register(RentalTransaction)
admin.site.register(RentalRefund)
admin.site.register(LandlordSettlement)
admin.site.register(LandlordIncident)
admin.site.register(RentalPenaltyRule)
admin.site.register(RentalDispute)
admin.site.register(RentalAuditLog)
