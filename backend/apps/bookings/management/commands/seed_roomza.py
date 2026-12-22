from datetime import timedelta
from decimal import Decimal
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.bookings.availability import make_aware_dt
from apps.bookings.models import AvailabilityBlock, Booking, Customer
from apps.core.phone import normalize_phone
from apps.locations.models import Location
from apps.properties.models import Property, PropertyImage
from apps.rentals.models import (
    LandlordProfile,
    RentalFeeRule,
    RentalProperty,
    RentalPropertyPhoto,
)


class Command(BaseCommand):
    help = "Seed ROOMZA Eswatini demonstration locations, luxury suites, admin user, and sample bookings."

    def handle(self, *args, **options):
        User = get_user_model()
        admin_user, created = User.objects.get_or_create(
            username="admin",
            defaults={
                "email": "concierge@roomza.sz",
                "first_name": "ROOMZA",
                "last_name": "Concierge",
                "is_staff": True,
                "is_superuser": True,
            },
        )
        if created:
            admin_user.set_password("RoomzaAdmin2026!")
            admin_user.save()
            self.stdout.write(self.style.SUCCESS("Created demo admin user: admin / RoomzaAdmin2026!"))

        locations_data = [
            {
                "name": "Ngwane Park",
                "slug": "ngwane-park",
                "region": "Manzini Urban",
                "tagline": "Leafy executive tranquillity minutes from Manzini CBD",
                "description": "Quiet tree-lined residential enclave known for private gated residences, fast access to Manzini shopping hubs, and serene evening ambiance.",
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
                "description": "Sophisticated residential heights combining panoramic views, crisp architectural homes, and effortless connectivity along the Mbabane-Manzini corridor.",
                "highlights": ["Hillside Vistas", "Elevated Privacy", "Executive Workspaces"],
                "latitude": Decimal("-26.473100"),
                "longitude": Decimal("31.371800"),
                "display_order": 2,
            },
            {
                "name": "Kwaluseni",
                "slug": "kwaluseni",
                "region": "Matsapha–Manzini Corridor",
                "tagline": "Smart-connected suites near UNESWA & Matsapha hub",
                "description": "Positioned right along Eswatini's commercial and academic pulse, ideal for visiting executives, consultants, and short flexible rest stops.",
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
                "description": "Discreet garden-level suites offering rapid MR3 highway access, secluded off-street parking, and tranquil courtyard greenery.",
                "highlights": ["Direct MR3 Access", "Private Courtyard", "Secure Parking"],
                "latitude": Decimal("-26.506100"),
                "longitude": Decimal("31.311200"),
                "display_order": 4,
            },
            {
                "name": "Mbikwakhe",
                "slug": "mbikwakhe",
                "region": "Ezulwini–Matsapha Ridge",
                "tagline": "Golden-hour horizon villas overlooking the valley",
                "description": "Private contemporary sanctuaries perched above the valley, designed for restorative overnight stays and unhurried afternoon escapes.",
                "highlights": ["Sunset Ridge Views", "Luxury Finishes", "Discreet Sanctuary"],
                "latitude": Decimal("-26.462800"),
                "longitude": Decimal("31.269400"),
                "display_order": 5,
            },
        ]

        locations_map = {}
        for item in locations_data:
            loc, _ = Location.objects.update_or_create(slug=item["slug"], defaults=item)
            locations_map[item["slug"]] = loc

        properties_data = [
            {
                "location": locations_map["ngwane-park"],
                "title": "The Obsidian Suite — Ngwane Park",
                "slug": "obsidian-suite-ngwane-park",
                "tagline": "Sunlit king studio with brushed-brass lighting and velvet headboard",
                "description": (
                    "Crafted for discerning short stays in Manzini, The Obsidian Suite blends crisp European hotel linens "
                    "with deep navy upholstery, oak floors, high-speed fiber Wi-Fi, Nespresso bar, and discreet keyless entry."
                ),
                "address_hint": "Private Cul-de-sac off Ngwane Park Drive, Manzini",
                "hourly_rate": Decimal("50.00"),
                "overnight_rate": Decimal("200.00"),
                "max_guests": 2,
                "bedrooms": 1,
                "bathrooms": 1,
                "area_sqm": 44,
                "amenities": ["Keyless Smart PIN", "High-Speed Fiber Wi-Fi", "King Posture Bed", "Rain Shower", "Nespresso & Tea Bar", "Private Gated Parking", "Climate Control"],
                "featured": True,
                "smart_lock_device_id": "RMZ-LOCK-NP01",
                "image": "/images/prop-ngwane-park.jpg",
            },
            {
                "location": locations_map["fairview"],
                "title": "Fairview Sky Loft",
                "slug": "fairview-sky-loft",
                "tagline": "Double-volume boutique loft with sculptural gold chandelier",
                "description": (
                    "An architectural two-tier sanctuary perched in Fairview North. Features a mezzanine king bedroom, "
                    "downstairs lounge with curated Eswatini art, frameless glass balustrade, and dedicated work alcove."
                ),
                "address_hint": "Fairview North Heights, Manzini",
                "hourly_rate": Decimal("50.00"),
                "overnight_rate": Decimal("200.00"),
                "max_guests": 2,
                "bedrooms": 1,
                "bathrooms": 1,
                "area_sqm": 58,
                "amenities": ["Double-Volume Lounge", "Keyless Smart PIN", "Fiber Wi-Fi", "4K Smart TV", "Dedicated Desk", "Private Terrace", "Secure Parking"],
                "featured": True,
                "smart_lock_device_id": "RMZ-LOCK-FV01",
                "image": "/images/prop-fairview.jpg",
            },
            {
                "location": locations_map["kwaluseni"],
                "title": "Kwaluseni Apex Smart Pod",
                "slug": "kwaluseni-apex-smart-pod",
                "tagline": "Tech-enabled executive suite minutes from Matsapha & UNESWA",
                "description": (
                    "Designed for seamless hourly focus sessions or restful overnights between business engagements. "
                    "Includes acoustic glazing, recessed warm cove lighting, dark slate spa bath, and instant smart access."
                ),
                "address_hint": "Kwaluseni Executive Precinct, near MR3",
                "hourly_rate": Decimal("50.00"),
                "overnight_rate": Decimal("200.00"),
                "max_guests": 2,
                "bedrooms": 1,
                "bathrooms": 1,
                "area_sqm": 38,
                "amenities": ["Acoustic Insulation", "Executive Workstation", "Gigabit Fiber", "Keyless Smart PIN", "Slate Walk-In Shower", "USB-C Fast Charging"],
                "featured": True,
                "smart_lock_device_id": "RMZ-LOCK-KW01",
                "image": "/images/prop-kwaluseni.jpg",
            },
            {
                "location": locations_map["mhlaleni"],
                "title": "Mhlaleni Courtyard Residence",
                "slug": "mhlaleni-courtyard-residence",
                "tagline": "Tranquil ground-level suite opening to a private stone terrace",
                "description": (
                    "Step straight from lush courtyard greenery into quiet modern luxury. Ideal for travelers seeking "
                    "instant highway proximity without sacrificing total privacy and calm."
                ),
                "address_hint": "Mhlaleni Private Villas, Matsapha Gateway",
                "hourly_rate": Decimal("50.00"),
                "overnight_rate": Decimal("200.00"),
                "max_guests": 2,
                "bedrooms": 1,
                "bathrooms": 1,
                "area_sqm": 46,
                "amenities": ["Private Courtyard Patio", "Keyless Smart PIN", "King Bed", "Mini Kitchenette", "Fiber Wi-Fi", "Covered Parking"],
                "featured": False,
                "smart_lock_device_id": "RMZ-LOCK-MH01",
                "image": "/images/prop-mhlaleni.jpg",
            },
            {
                "location": locations_map["mbikwakhe"],
                "title": "Mbikwakhe Horizon Pavilion",
                "slug": "mbikwakhe-horizon-pavilion",
                "tagline": "Golden-hour panoramic villa suite with timber ceiling & lounge",
                "description": (
                    "Our signature sunset retreat in Mbikwakhe. Floor-to-ceiling views across the Eswatini valley, "
                    "sculpted navy velvet seating, honed marble table, and effortless 24/7 digital check-in."
                ),
                "address_hint": "Mbikwakhe Ridge, Ezulwini–Matsapha Corridor",
                "hourly_rate": Decimal("50.00"),
                "overnight_rate": Decimal("200.00"),
                "max_guests": 3,
                "bedrooms": 1,
                "bathrooms": 1,
                "area_sqm": 64,
                "amenities": ["Panoramic Valley Views", "Private Lounge", "Keyless Smart PIN", "Soaking Tub & Shower", "Fiber Wi-Fi", "Espresso Machine", "Gated Estate"],
                "featured": True,
                "smart_lock_device_id": "RMZ-LOCK-MB01",
                "image": "/images/prop-mbikwakhe.jpg",
            },
        ]

        created_props = []
        for pdata in properties_data:
            image_path = pdata.pop("image")
            prop, _ = Property.objects.update_or_create(slug=pdata["slug"], defaults=pdata)
            if not prop.images.exists():
                PropertyImage.objects.create(
                    property=prop,
                    external_url=image_path,
                    caption=prop.title,
                    is_primary=True,
                    sort_order=0,
                )
            created_props.append(prop)

        def ensure_demo_guest(full_name: str, email: str, phone: str) -> Customer:
            first_name, _, last_name = full_name.partition(" ")
            user, user_created = User.objects.get_or_create(
                username=email,
                defaults={"email": email, "first_name": first_name, "last_name": last_name},
            )
            if user_created:
                user.set_password("RoomzaGuest2026!")
                user.save(update_fields=["password"])
            customer, _ = Customer.objects.get_or_create(
                email=email,
                defaults={
                    "full_name": full_name,
                    "phone": phone,
                    "whatsapp_number": normalize_phone(phone),
                },
            )
            changed = False
            if not customer.user_id:
                customer.user = user
                changed = True
            if not customer.whatsapp_number:
                customer.whatsapp_number = normalize_phone(phone)
                changed = True
            if customer.identity_status != "VERIFIED":
                customer.identity_status = "VERIFIED"
                customer.identity_verified_at = customer.identity_verified_at or timezone.now()
                changed = True
            if changed:
                customer.save()
            return customer

        # Seed realistic demo reservations only if no bookings exist yet
        if not Booking.objects.exists():
            today = timezone.localdate()
            tomorrow = today + timedelta(days=1)

            c1 = ensure_demo_guest("Sipho Dlamini", "sipho.dlamini@example.sz", "+268 7612 4401")
            c2 = ensure_demo_guest("Nomcebo Nkosi", "nomcebo.nkosi@example.sz", "+268 7845 9012")
            c3 = ensure_demo_guest("Thandeka Mamba", "thandeka.mamba@example.sz", "+268 7690 3318")

            # Confirmed hourly booking tomorrow 10:00 - 13:00 at Obsidian Suite
            Booking.objects.create(
                reference="RMZ-DEMO01",
                property=created_props[0],
                customer=c1,
                booking_type="HOURLY",
                start_datetime=make_aware_dt(tomorrow, 10),
                end_datetime=make_aware_dt(tomorrow, 13),
                duration_hours=3,
                guests_count=1,
                unit_price=Decimal("50.00"),
                total_price=Decimal("150.00"),
                status="CONFIRMED",
                payment_status="PAID",
                access_password="482910",
                access_instructions="Use gate code *120# at Ngwane Park gate, then enter PIN 482910# at Suite 1.",
            )

            # Confirmed overnight booking in 2 days at Fairview Sky Loft
            day2 = today + timedelta(days=2)
            Booking.objects.create(
                reference="RMZ-DEMO02",
                property=created_props[1],
                customer=c2,
                booking_type="OVERNIGHT",
                start_datetime=make_aware_dt(day2, 19),
                end_datetime=make_aware_dt(day2 + timedelta(days=1), 7),
                nights=1,
                guests_count=2,
                unit_price=Decimal("200.00"),
                total_price=Decimal("200.00"),
                status="CONFIRMED",
                payment_status="PAID",
                access_password="739154",
                access_instructions="Proceed to Loft Door B and enter PIN 739154#.",
            )

            # Pending hourly booking tomorrow 15:00 - 17:00 at Kwaluseni
            Booking.objects.create(
                reference="RMZ-DEMO03",
                property=created_props[2],
                customer=c3,
                booking_type="HOURLY",
                start_datetime=make_aware_dt(tomorrow, 15),
                end_datetime=make_aware_dt(tomorrow, 17),
                duration_hours=2,
                guests_count=1,
                unit_price=Decimal("50.00"),
                total_price=Decimal("100.00"),
                status="PENDING",
                payment_status="UNPAID",
                special_requests="Early tea setup requested.",
            )

            # Sample maintenance block 4 days from now on Mbikwakhe
            day4 = today + timedelta(days=4)
            AvailabilityBlock.objects.create(
                property=created_props[4],
                start_datetime=make_aware_dt(day4, 9),
                end_datetime=make_aware_dt(day4, 13),
                reason="Quarterly smart-lock calibration & deep suite detailing",
            )

        rental_location = locations_map["ngwane-park"]
        rental_location_2 = locations_map["fairview"]
        demo_landlord_user, landlord_user_created = User.objects.get_or_create(
            username="landlord@roomza.sz",
            defaults={"email": "landlord@roomza.sz", "first_name": "Demo", "last_name": "Landlord"},
        )
        if landlord_user_created:
            demo_landlord_user.set_password("RoomzaLandlord2026!")
            demo_landlord_user.save(update_fields=["password"])
        demo_landlord_customer, _ = Customer.objects.get_or_create(
            email="landlord@roomza.sz",
            defaults={
                "full_name": "Demo Landlord",
                "phone": "+268 7600 9000",
                "whatsapp_number": normalize_phone("+268 7600 9000"),
            },
        )
        landlord_customer_fields = []
        if not demo_landlord_customer.user_id:
            demo_landlord_customer.user = demo_landlord_user
            landlord_customer_fields.append("user")
        if demo_landlord_customer.identity_status != "VERIFIED":
            demo_landlord_customer.identity_status = "VERIFIED"
            demo_landlord_customer.identity_verified_at = (
                demo_landlord_customer.identity_verified_at or timezone.now()
            )
            landlord_customer_fields.extend(["identity_status", "identity_verified_at"])
        if not demo_landlord_customer.whatsapp_number:
            demo_landlord_customer.whatsapp_number = normalize_phone("+268 7600 9000")
            landlord_customer_fields.append("whatsapp_number")
        if landlord_customer_fields:
            demo_landlord_customer.save(update_fields=landlord_customer_fields + ["updated_at"])
        demo_landlord, _ = LandlordProfile.objects.get_or_create(
            customer=demo_landlord_customer,
            defaults={
                "business_name": "Roomza Demo Landlord",
                "contact_phone": "+268 7600 9000",
                "status": LandlordProfile.STATUS_VERIFIED,
                "terms_version": "2026-01",
                "terms_accepted_at": timezone.now(),
                "verified_at": timezone.now(),
                "verified_by": admin_user,
            },
        )
        demo_rentals = [
            {
                "location": rental_location,
                "title": "Ngwane Park Family House",
                "slug": "ngwane-park-family-house",
                "description": "A bright two-bedroom family house in Ngwane Park with secure off-street parking, a private garden and reliable water storage.",
                "town": "Manzini",
                "neighbourhood": "Ngwane Park",
                "property_type": "HOUSE",
                "monthly_rent": Decimal("4500.00"),
                "bedrooms": 2,
                "bathrooms": Decimal("1.0"),
                "furnished": "UNFURNISHED",
                "amenities": ["Secure parking", "Garden", "Water tank"],
                "image": "/images/prop-ngwane-park.jpg",
                "featured": True,
            },
            {
                "location": rental_location_2,
                "title": "Fairview Modern Apartment",
                "slug": "fairview-modern-apartment",
                "description": "A contemporary one-bedroom furnished apartment in Fairview with open-plan living, workspace and secure parking.",
                "town": "Manzini",
                "neighbourhood": "Fairview",
                "property_type": "APARTMENT",
                "monthly_rent": Decimal("3800.00"),
                "bedrooms": 1,
                "bathrooms": Decimal("1.0"),
                "furnished": "FURNISHED",
                "amenities": ["Furnished", "Wi-Fi ready", "Secure parking"],
                "image": "/images/prop-fairview.jpg",
                "featured": True,
            },
        ]
        for rental_data in demo_rentals:
            image_path = rental_data.pop("image")
            demo_prop, _ = RentalProperty.objects.get_or_create(
                slug=rental_data["slug"],
                defaults={
                    "landlord": demo_landlord,
                    "moderation_status": "APPROVED",
                    "availability_status": "AVAILABLE",
                    "approved_at": timezone.now(),
                    "approved_by": admin_user,
                    "ownership_authorization": "Demo listing seeded for local development.",
                    **rental_data,
                },
            )
            if not demo_prop.photos.exists():
                RentalPropertyPhoto.objects.create(
                    property=demo_prop,
                    external_url=image_path,
                    caption=demo_prop.title,
                    is_primary=True,
                    sort_order=0,
                    content_type="external",
                )
        default_rules = [
            (
                "Viewing reservation fee",
                RentalFeeRule.FEE_VIEWING_RESERVATION,
                "100.00",
                True,
                "100.00",
                "Paid with the finder's fee after landlord confirmation. Refundable under the disclosed policy; admin review and manual processing required.",
            ),
            (
                "Tenant finder's fee",
                RentalFeeRule.FEE_TENANT_FINDER,
                "500.00",
                True,
                "100.00",
                "Paid together with the reservation fee after landlord confirmation. Refundable under the disclosed policy until a successful rental is confirmed by the tenant; admin review required.",
            ),
            (
                "Landlord listing fee",
                RentalFeeRule.FEE_LANDLORD_LISTING,
                "100.00",
                False,
                "0.00",
                "No upfront landlord listing fee. Deducted from the tenant payment only when the tenant confirms a successful rental.",
            ),
        ]
        for name, fee_type, fixed, refundable, refund_pct, policy_note in default_rules:
            RentalFeeRule.objects.update_or_create(
                name=name,
                defaults={
                    "fee_type": fee_type,
                    "amount_type": RentalFeeRule.AMOUNT_FIXED,
                    "fixed_amount": Decimal(fixed),
                    "refundable": refundable,
                    "refund_percentage": Decimal(refund_pct),
                    "refund_policy_note": policy_note,
                    "is_active": True,
                },
            )

        self.stdout.write(
            self.style.SUCCESS(
                "ROOMZA database seeded with Eswatini locations, suites, demo bookings, demo rentals and fee rules."
            )
        )
