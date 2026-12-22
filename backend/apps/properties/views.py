from django.db.models import Q
from rest_framework import permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from .models import Property, PropertyImage
from .serializers import (
    PropertyAdminSerializer,
    PropertyImageSerializer,
    PropertyPublicSerializer,
)


class PublicPropertyViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = PropertyPublicSerializer
    permission_classes = [permissions.AllowAny]
    lookup_field = "slug"

    def get_queryset(self):
        qs = Property.objects.filter(is_active=True, location__is_active=True).select_related("location").prefetch_related("images")
        location_slug = self.request.query_params.get("location")
        featured = self.request.query_params.get("featured")
        booking_type = self.request.query_params.get("booking_type")
        search = self.request.query_params.get("search")

        if location_slug and location_slug != "all":
            qs = qs.filter(location__slug=location_slug)
        if featured in ("true", "1", "yes"):
            qs = qs.filter(featured=True)
        if booking_type == "HOURLY":
            qs = qs.filter(allows_hourly=True)
        elif booking_type == "OVERNIGHT":
            qs = qs.filter(allows_overnight=True)
        if search:
            qs = qs.filter(
                Q(title__icontains=search)
                | Q(tagline__icontains=search)
                | Q(location__name__icontains=search)
                | Q(description__icontains=search)
            )
        return qs


class AdminPropertyViewSet(viewsets.ModelViewSet):
    queryset = Property.objects.all().select_related("location").prefetch_related("images")
    serializer_class = PropertyAdminSerializer
    permission_classes = [permissions.IsAdminUser]

    @action(
        detail=True,
        methods=["post"],
        url_path="upload-image",
        parser_classes=[MultiPartParser, FormParser, JSONParser],
    )
    def upload_image(self, request, pk=None):
        prop = self.get_object()
        image_file = request.FILES.get("image")
        external_url = request.data.get("external_url", "")
        caption = request.data.get("caption", "")
        is_primary = str(request.data.get("is_primary", "false")).lower() in ("true", "1", "yes")

        if not image_file and not external_url:
            return Response(
                {"detail": "Provide either an image file or an external_url."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if is_primary:
            prop.images.update(is_primary=False)

        img = PropertyImage.objects.create(
            property=prop,
            image=image_file,
            external_url=external_url,
            caption=caption,
            is_primary=is_primary or not prop.images.exists(),
            sort_order=prop.images.count(),
        )
        return Response(
            PropertyImageSerializer(img, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )

    @action(detail=True, methods=["delete"], url_path=r"images/(?P<image_id>\d+)")
    def delete_image(self, request, pk=None, image_id=None):
        prop = self.get_object()
        img = prop.images.filter(id=image_id).first()
        if not img:
            return Response({"detail": "Image not found."}, status=status.HTTP_404_NOT_FOUND)
        was_primary = img.is_primary
        img.delete()
        if was_primary:
            next_img = prop.images.first()
            if next_img:
                next_img.is_primary = True
                next_img.save(update_fields=["is_primary"])
        return Response(status=status.HTTP_204_NO_CONTENT)
