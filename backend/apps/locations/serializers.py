from rest_framework import serializers
from .models import Location


class LocationSerializer(serializers.ModelSerializer):
    property_count = serializers.SerializerMethodField()

    class Meta:
        model = Location
        fields = [
            "id",
            "name",
            "slug",
            "region",
            "tagline",
            "description",
            "highlights",
            "latitude",
            "longitude",
            "is_active",
            "display_order",
            "property_count",
        ]

    def get_property_count(self, obj) -> int:
        return obj.properties.filter(is_active=True).count()
