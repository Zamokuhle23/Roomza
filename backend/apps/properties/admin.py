from django.contrib import admin
from .models import Property, PropertyImage


class PropertyImageInline(admin.TabularInline):
    model = PropertyImage
    extra = 1


@admin.register(Property)
class PropertyAdmin(admin.ModelAdmin):
    list_display = ("title", "location", "hourly_rate", "overnight_rate", "featured", "is_active")
    list_filter = ("location", "featured", "is_active")
    prepopulated_fields = {"slug": ("title",)}
    inlines = [PropertyImageInline]
