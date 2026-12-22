from rest_framework import serializers
from apps.locations.serializers import LocationSerializer
from .models import Property, PropertyImage


class PropertyImageSerializer(serializers.ModelSerializer):
    url = serializers.SerializerMethodField()

    class Meta:
        model = PropertyImage
        fields = ["id", "url", "external_url", "caption", "is_primary", "sort_order"]

    def get_url(self, obj) -> str:
        request = self.context.get("request")
        return obj.get_url(request=request)


class PropertyPublicSerializer(serializers.ModelSerializer):
    location = LocationSerializer(read_only=True)
    images = PropertyImageSerializer(many=True, read_only=True)
    primary_image = serializers.SerializerMethodField()
    available_durations = serializers.SerializerMethodField()

    class Meta:
        model = Property
        fields = [
            "id",
            "title",
            "slug",
            "tagline",
            "description",
            "address_hint",
            "location",
            "hourly_rate",
            "overnight_rate",
            "allows_hourly",
            "allows_overnight",
            "min_hours",
            "max_hours",
            "max_guests",
            "bedrooms",
            "bathrooms",
            "area_sqm",
            "amenities",
            "featured",
            "is_active",
            "images",
            "primary_image",
            "available_durations",
        ]

    def get_primary_image(self, obj) -> str:
        request = self.context.get("request")
        primary = obj.images.filter(is_primary=True).first() or obj.images.first()
        return primary.get_url(request=request) if primary else ""

    def get_available_durations(self, obj) -> list[str]:
        durations = []
        if obj.allows_hourly:
            durations.append(f"{obj.min_hours}–{obj.max_hours} Hours")
        if obj.allows_overnight:
            durations.append("Overnight (19:00–07:00)")
        return durations


class PropertyAdminSerializer(serializers.ModelSerializer):
    location_detail = LocationSerializer(source="location", read_only=True)
    images = PropertyImageSerializer(many=True, read_only=True)
    primary_image = serializers.SerializerMethodField()

    class Meta:
        model = Property
        fields = [
            "id",
            "location",
            "location_detail",
            "title",
            "slug",
            "tagline",
            "description",
            "address_hint",
            "hourly_rate",
            "overnight_rate",
            "allows_hourly",
            "allows_overnight",
            "min_hours",
            "max_hours",
            "max_guests",
            "bedrooms",
            "bathrooms",
            "area_sqm",
            "amenities",
            "featured",
            "is_active",
            "turnaround_minutes",
            "smart_lock_provider",
            "smart_lock_device_id",
            "default_access_instructions",
            "images",
            "primary_image",
            "created_at",
            "updated_at",
        ]

    def get_primary_image(self, obj) -> str:
        request = self.context.get("request")
        primary = obj.images.filter(is_primary=True).first() or obj.images.first()
        return primary.get_url(request=request) if primary else ""
