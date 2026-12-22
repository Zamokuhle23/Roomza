from decimal import Decimal
from django.db import models
from django.utils.text import slugify
from apps.locations.models import Location


class Property(models.Model):
    SMART_LOCK_CHOICES = [
        ("manual", "Manual PIN Assignment"),
        ("smart_lock_api", "Automated Smart Lock API"),
    ]

    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="properties")
    title = models.CharField(max_length=160)
    slug = models.SlugField(max_length=180, unique=True, blank=True)
    tagline = models.CharField(max_length=240, blank=True)
    description = models.TextField()
    address_hint = models.CharField(max_length=240, blank=True)

    hourly_rate = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("50.00"))
    overnight_rate = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("200.00"))
    allows_hourly = models.BooleanField(default=True)
    allows_overnight = models.BooleanField(default=True)
    min_hours = models.PositiveSmallIntegerField(default=1)
    max_hours = models.PositiveSmallIntegerField(default=8)

    max_guests = models.PositiveSmallIntegerField(default=2)
    bedrooms = models.PositiveSmallIntegerField(default=1)
    bathrooms = models.PositiveSmallIntegerField(default=1)
    area_sqm = models.PositiveIntegerField(default=42)
    amenities = models.JSONField(default=list, blank=True)

    featured = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    turnaround_minutes = models.PositiveSmallIntegerField(default=0)

    smart_lock_provider = models.CharField(max_length=32, choices=SMART_LOCK_CHOICES, default="manual")
    smart_lock_device_id = models.CharField(max_length=120, blank=True)
    default_access_instructions = models.TextField(
        blank=True,
        default="Proceed to the main smart keypad beside the suite entrance and enter your PIN followed by #.",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-featured", "location__display_order", "title"]
        verbose_name_plural = "Properties"

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(self.title)
            slug = base
            counter = 1
            while Property.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug = f"{base}-{counter}"
                counter += 1
            self.slug = slug
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.title} — {self.location.name}"


class PropertyImage(models.Model):
    property = models.ForeignKey(Property, on_delete=models.CASCADE, related_name="images")
    image = models.ImageField(upload_to="properties/", blank=True, null=True)
    external_url = models.CharField(max_length=500, blank=True)
    caption = models.CharField(max_length=200, blank=True)
    is_primary = models.BooleanField(default=False)
    sort_order = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-is_primary", "sort_order", "id"]

    def get_url(self, request=None) -> str:
        if self.image:
            if request:
                return request.build_absolute_uri(self.image.url)
            return self.image.url
        return self.external_url

    def __str__(self):
        return f"Image for {self.property.title}"
