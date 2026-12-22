from django.contrib import admin
from .models import Location

@admin.register(Location)
class LocationAdmin(admin.ModelAdmin):
    list_display = ("name", "region", "is_active", "display_order")
    prepopulated_fields = {"slug": ("name",)}
