from decimal import Decimal

from django.core.management.base import BaseCommand

from apps.locations.models import Location

LOCATIONS = [
    {
        "name": "Ngwane Park",
        "slug": "ngwane-park",
        "region": "Manzini Urban",
        "tagline": "Leafy executive tranquillity minutes from Manzini CBD",
        "description": "Quiet tree-lined residential enclave known for private gated residences and fast access to Manzini shopping hubs.",
        "highlights": ["3 min to Manzini Mall", "Quiet Residential Enclave", "24/7 Private Access"],
        "latitude": Decimal("-26.489200"),
        "longitude": Decimal("31.384500"),
        "display_order": 1,
    },
    {
        "name": "Fairview",
        "slug": "fairview",
        "region": "Manzini North",
        "tagline": "Elevated modern residences with hillside vistas",
        "description": "Sophisticated residential heights along the Mbabane-Manzini corridor with panoramic views and easy connectivity.",
        "highlights": ["Hillside Vistas", "Elevated Privacy", "Executive Workspaces"],
        "latitude": Decimal("-26.473100"),
        "longitude": Decimal("31.371800"),
        "display_order": 2,
    },
    {
        "name": "Kwaluseni",
        "slug": "kwaluseni",
        "region": "Matsapha-Manzini Corridor",
        "tagline": "Smart-connected suites near UNESWA & Matsapha hub",
        "description": "Located along Eswatini's commercial and academic corridor, ideal for visiting executives and flexible short stays.",
        "highlights": ["Near UNESWA & Matsapha", "Gigabit Fiber Ready", "Keyless Smart Entry"],
        "latitude": Decimal("-26.484700"),
        "longitude": Decimal("31.318900"),
        "display_order": 3,
    },
    {
        "name": "Mhlaleni",
        "slug": "mhlaleni",
        "region": "Matsapha Gateway",
        "tagline": "Serene courtyard retreats just off the MR3 highway",
        "description": "Discreet garden-level suites with rapid MR3 highway access, secluded off-street parking and courtyard greenery.",
        "highlights": ["Direct MR3 Access", "Private Courtyard", "Secure Parking"],
        "latitude": Decimal("-26.506100"),
        "longitude": Decimal("31.311200"),
        "display_order": 4,
    },
    {
        "name": "Mbikwakhe",
        "slug": "mbikwakhe",
        "region": "Ezulwini-Matsapha Ridge",
        "tagline": "Peaceful ridge-side short-stay retreats",
        "description": "Quiet ridge-side neighbourhood with easy access to Ezulwini, Matsapha and Manzini business hubs.",
        "highlights": ["Scenic Ridge Views", "Easy Highway Access", "Secure Off-Street Parking"],
        "latitude": Decimal("-26.458000"),
        "longitude": Decimal("31.335000"),
        "display_order": 5,
    },
]


class Command(BaseCommand):
    help = "Create or update the initial Eswatini operating locations without adding demo properties or users."

    def handle(self, *args, **options):
        for item in LOCATIONS:
            Location.objects.update_or_create(
                slug=item["slug"],
                defaults={**item, "is_active": True},
            )
        self.stdout.write(self.style.SUCCESS(f"Initial locations ready ({len(LOCATIONS)} locations)."))
