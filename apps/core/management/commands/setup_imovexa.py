import datetime
import getpass
import os
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone
from apps.accounts.models import CustomUser
from apps.catalog.models import Category, SubCategory, Location, Listing
from apps.inquiries.models import Inquiry, Appointment, InquiryMessage
from apps.core.models import ActivityLog


class Command(BaseCommand):
    help = (
        "Seed Imovexa categories, accounts, and sample listings. Set IMOVEXA_HOD_EMAIL "
        "and provide a password when creating a new HOD account."
    )

    def _create_hod(self):
        email = os.getenv('IMOVEXA_HOD_EMAIL')
        hods = CustomUser.objects.filter(role=CustomUser.Role.HOD)
        hod = hods.filter(email=email).first() if email else hods.order_by('pk').first()
        if hod:
            self.stdout.write(f"HOD account already exists: {hod.email}")
            return hod
        if not email:
            raise CommandError('Set IMOVEXA_HOD_EMAIL before creating the initial HOD account.')
        if CustomUser.objects.filter(email=email).exists():
            raise CommandError('The configured HOD email belongs to a non-HOD account.')

        password = os.getenv('IMOVEXA_HOD_PASSWORD')
        if password is None:
            password = getpass.getpass('Set initial HOD password: ')
            confirmation = getpass.getpass('Confirm initial HOD password: ')
            if password != confirmation:
                raise CommandError('The HOD passwords did not match.')
        if not password:
            raise CommandError('Set IMOVEXA_HOD_PASSWORD or enter a non-empty password.')

        candidate = CustomUser(email=email, full_name='Dr. Paul Nguemo (HOD)')
        try:
            validate_password(password, user=candidate)
        except ValidationError as exc:
            raise CommandError('The HOD password does not meet the configured password requirements.') from exc

        hod = CustomUser.objects.create_superuser(
            email=email,
            password=password,
            full_name='Dr. Paul Nguemo (HOD)',
            phone_number='+237 670 11 22 33',
            whatsapp_number='+237 670 11 22 33',
        )
        self.stdout.write(self.style.SUCCESS(f"Created HOD account: {hod.email}"))
        return hod

    def handle(self, *args, **options):
        self.stdout.write(self.style.NOTICE("Setting up Imovexa platform seed data..."))

        # 1. Create HOD Superuser
        hod = self._create_hod()

        # 2. Create Approved Coordinator A (Douala Properties)
        coord1, created = CustomUser.objects.get_or_create(
            email='coordinator.douala@imovexa.cm',
            defaults={
                'full_name': 'Marcelle Tchinda',
                'phone_number': '+237 690 44 55 66',
                'whatsapp_number': '+237 690 44 55 66',
                'agency_name': 'Chirak & Akwa Real Estate Partners',
                'bio': 'Specialist in residential properties and apartments in Douala.',
                'role': CustomUser.Role.COORDINATOR,
                'status': CustomUser.Status.ACTIVE,
                'is_approved': True,
                'approved_by': hod,
                'approved_at': timezone.now(),
            }
        )
        if created:
            coord1.set_unusable_password()
            coord1.save()
            self.stdout.write(self.style.SUCCESS(f"Created Coordinator 1: {coord1.email}"))

        # 3. Create Approved Coordinator B (Automotive Specialist)
        coord2, created = CustomUser.objects.get_or_create(
            email='auto.dealer@imovexa.cm',
            defaults={
                'full_name': 'Jean-Luc Kamga',
                'phone_number': '+237 655 77 88 99',
                'whatsapp_number': '+237 655 77 88 99',
                'agency_name': 'Littoral Premium Motors',
                'bio': 'Verified automotive dealer with over 10 years experience.',
                'role': CustomUser.Role.COORDINATOR,
                'status': CustomUser.Status.ACTIVE,
                'is_approved': True,
                'approved_by': hod,
                'approved_at': timezone.now(),
            }
        )
        if created:
            coord2.set_unusable_password()
            coord2.save()
            self.stdout.write(self.style.SUCCESS(f"Created Coordinator 2: {coord2.email}"))

        # 4. Create Pending Coordinator C (For HOD approval demonstration)
        coord_pending, created = CustomUser.objects.get_or_create(
            email='prospective@imovexa.cm',
            defaults={
                'full_name': 'Brenda Fotso',
                'phone_number': '+237 671 22 33 44',
                'agency_name': 'Bastos Prestige Homes',
                'bio': 'Independent agent managing luxury rentals in Yaoundé.',
                'role': CustomUser.Role.COORDINATOR,
                'status': CustomUser.Status.PENDING_APPROVAL,
                'is_approved': False,
            }
        )
        if created:
            coord_pending.set_unusable_password()
            coord_pending.save()
            self.stdout.write(self.style.SUCCESS(f"Created Pending Coordinator: {coord_pending.email}"))

        # 5. Create Categories & Subcategories
        categories_data = [
            {
                'name': 'Residential Properties',
                'slug': 'residential',
                'type': Category.CategoryType.PROPERTY,
                'icon': 'bi-house-door',
                'desc': 'Houses, apartments, studios, and individual rooms for rent or sale.',
                'subcategories': ['House', 'Apartment', 'Studio', 'Room', 'Villa']
            },
            {
                'name': 'Land & Plots',
                'slug': 'land',
                'type': Category.CategoryType.LAND,
                'icon': 'bi-bounding-box',
                'desc': 'Titled and demarcated plots for residential, commercial or agricultural usage.',
                'subcategories': ['Residential Plot', 'Commercial Land', 'Agricultural Land']
            },
            {
                'name': 'Vehicles',
                'slug': 'vehicles',
                'type': Category.CategoryType.VEHICLE,
                'icon': 'bi-car-front',
                'desc': 'Cars, SUVs, vans, buses, and commercial vehicles available for rent or purchase.',
                'subcategories': ['Car / Sedan', 'SUV / 4x4', 'Van / Minibus', 'Motorcycle']
            },
            {
                'name': 'Commercial Properties',
                'slug': 'commercial',
                'type': Category.CategoryType.COMMERCIAL,
                'icon': 'bi-building',
                'desc': 'Shops, office spaces, warehouses, and business premises.',
                'subcategories': ['Shop / Boutique', 'Office Space', 'Warehouse']
            },
        ]

        subcats = {}
        for idx, cat_data in enumerate(categories_data):
            category, _ = Category.objects.get_or_create(
                slug=cat_data['slug'],
                defaults={
                    'name': cat_data['name'],
                    'category_type': cat_data['type'],
                    'icon': cat_data['icon'],
                    'description': cat_data['desc'],
                    'sort_order': idx,
                    'is_active': True,
                }
            )
            for s_idx, sub_name in enumerate(cat_data['subcategories']):
                sub, _ = SubCategory.objects.get_or_create(
                    category=category,
                    name=sub_name,
                    defaults={'sort_order': s_idx, 'is_active': True}
                )
                subcats[f"{category.slug}:{sub_name}"] = sub

        self.stdout.write(self.style.SUCCESS("Categories and Subcategories initialized."))

        # 6. Seed Sample Listings
        # Listing 1: House for rent in Chirak (Matches prompt's exact scenario!)
        loc1, _ = Location.objects.get_or_create(
            quarter_or_neighborhood='Chirak',
            city='Douala',
            defaults={
                'country': 'Cameroon',
                'region_or_state': 'Littoral',
                'nearby_landmark': 'Near Chirak Total Junction / 50m from St. Paul School',
                'street_address': 'Rue des Manguiers, Chirak',
                'latitude': 4.062000,
                'longitude': 9.734000,
                'is_exact_address_hidden': False,
            }
        )

        listing1, created1 = Listing.objects.get_or_create(
            reference_code='IMX-HOU-CHIRAK',
            defaults={
                'title': 'Spacious 3-Bedroom House for Rent in Chirak',
                'coordinator': coord1,
                'category': Category.objects.get(slug='residential'),
                'subcategory': subcats['residential:House'],
                'location': loc1,
                'listing_type': Listing.TransactionType.RENT,
                'price': 85000,
                'currency': 'FCFA',
                'price_period': Listing.PricePeriod.MONTHLY,
                'is_price_negotiable': True,
                'status': Listing.Status.AVAILABLE,
                'bedrooms': 3,
                'bathrooms': 2,
                'living_rooms': 1,
                'kitchen_type': 'Modern tiled kitchen with cabinets',
                'surface_area_sqm': 160,
                'has_water_borehole': True,
                'has_electricity_meter': True,
                'has_parking': True,
                'is_furnished': False,
                'description': (
                    "Beautiful standalone 3-bedroom family house situated in the calm, accessible neighborhood of Chirak, Douala.\n\n"
                    "- 3 large bedrooms with built-in wardrobes\n"
                    "- 2 modern bathrooms with hot water facility\n"
                    "- Large ventilated living and dining room\n"
                    "- Dedicated water borehole ensuring 24/7 water availability\n"
                    "- Personal Enéo electricity prepaid meter\n"
                    "- Secure gated compound with parking for up to 2 vehicles\n"
                    "- Proximity to Chirak market, taxi stands, and schools."
                ),
                'is_featured': True,
            }
        )

        # Listing 2: Furnished Apartment in Bonapriso
        loc2, _ = Location.objects.get_or_create(
            quarter_or_neighborhood='Bonapriso',
            city='Douala',
            defaults={
                'country': 'Cameroon',
                'region_or_state': 'Littoral',
                'nearby_landmark': 'Behind Energy Club',
                'street_address': 'Avenue de Gaulle',
                'latitude': 4.027000,
                'longitude': 9.702000,
                'is_exact_address_hidden': False,
            }
        )

        listing2, _ = Listing.objects.get_or_create(
            reference_code='IMX-APT-BONAP',
            defaults={
                'title': 'Luxury 2-Bedroom Furnished Apartment in Bonapriso',
                'coordinator': coord1,
                'category': Category.objects.get(slug='residential'),
                'subcategory': subcats['residential:Apartment'],
                'location': loc2,
                'listing_type': Listing.TransactionType.RENT,
                'price': 250000,
                'currency': 'FCFA',
                'price_period': Listing.PricePeriod.MONTHLY,
                'status': Listing.Status.AVAILABLE,
                'bedrooms': 2,
                'bathrooms': 2,
                'living_rooms': 1,
                'is_furnished': True,
                'has_parking': True,
                'has_water_borehole': True,
                'description': "High-standard furnished apartment located in the prestigious Bonapriso district. High-speed Wi-Fi, 24/7 security guard, and standby generator.",
                'is_featured': True,
            }
        )

        # Listing 3: Toyota RAV4 SUV in Akwa (Vehicles)
        loc3, _ = Location.objects.get_or_create(
            quarter_or_neighborhood='Akwa',
            city='Douala',
            defaults={
                'country': 'Cameroon',
                'region_or_state': 'Littoral',
                'nearby_landmark': 'Opposite Hotel Prince de Galles',
                'latitude': 4.051000,
                'longitude': 9.704000,
            }
        )

        listing3, _ = Listing.objects.get_or_create(
            reference_code='IMX-CAR-RAV4',
            defaults={
                'title': 'Toyota RAV4 2021 XLE Automatic - Pristine Condition',
                'coordinator': coord2,
                'category': Category.objects.get(slug='vehicles'),
                'subcategory': subcats['vehicles:SUV / 4x4'],
                'location': loc3,
                'listing_type': Listing.TransactionType.SALE,
                'sale_review_status': Listing.SaleReviewStatus.APPROVED,
                'price': 14500000,
                'currency': 'FCFA',
                'price_period': Listing.PricePeriod.ONE_TIME,
                'status': Listing.Status.AVAILABLE,
                'vehicle_make': 'Toyota',
                'vehicle_model': 'RAV4 XLE',
                'vehicle_year': 2021,
                'mileage_km': 38000,
                'transmission': Listing.Transmission.AUTOMATIC,
                'fuel_type': Listing.FuelType.PETROL,
                'vehicle_color': 'Metallic Silver',
                'description': "Direct import, clean customs cleared, full options with reverse camera, keyless entry, leather seats, and cold AC. Test drives available upon booking.",
                'is_featured': True,
            }
        )

        # Listing 4: Land Plot in Chirak
        loc4, _ = Location.objects.get_or_create(
            quarter_or_neighborhood='Chirak',
            city='Douala',
            nearby_landmark='500m from new bypass road',
            defaults={
                'country': 'Cameroon',
                'region_or_state': 'Littoral',
                'latitude': 4.065000,
                'longitude': 9.738000,
            }
        )

        listing4, _ = Listing.objects.get_or_create(
            reference_code='IMX-LND-CHIRAK',
            defaults={
                'title': '500m² Titled Residential Plot in Chirak',
                'coordinator': coord1,
                'category': Category.objects.get(slug='land'),
                'subcategory': subcats['land:Residential Plot'],
                'location': loc4,
                'listing_type': Listing.TransactionType.SALE,
                'sale_review_status': Listing.SaleReviewStatus.APPROVED,
                'price': 12000000,
                'currency': 'FCFA',
                'price_period': Listing.PricePeriod.ONE_TIME,
                'status': Listing.Status.AVAILABLE,
                'land_size_sqm': 500,
                'has_land_title': True,
                'zoning_type': 'Residential',
                'description': "Ready-to-build flat plot with official Land Title (Titre Foncier disponible). Electricity and water network already available on the street.",
            }
        )

        # Listing 5: Rented House in Chirak (For status demonstration)
        loc5, _ = Location.objects.get_or_create(
            quarter_or_neighborhood='Chirak',
            city='Douala',
            nearby_landmark='Near Chirak Chapel',
            defaults={
                'country': 'Cameroon',
                'region_or_state': 'Littoral',
            }
        )

        listing5, _ = Listing.objects.get_or_create(
            reference_code='IMX-HOU-RENTED',
            defaults={
                'title': 'Modern 2-Bedroom Apartment in Chirak (Rented)',
                'coordinator': coord1,
                'category': Category.objects.get(slug='residential'),
                'subcategory': subcats['residential:Apartment'],
                'location': loc5,
                'listing_type': Listing.TransactionType.RENT,
                'price': 60000,
                'currency': 'FCFA',
                'status': Listing.Status.RENTED,
                'bedrooms': 2,
                'bathrooms': 1,
                'description': "Successfully rented to a client through Imovexa coordinator.",
            }
        )

        self.stdout.write(self.style.SUCCESS("Sample listings created successfully."))

        # 7. Seed Sample Inquiries & Appointments
        inq1, inq1_created = Inquiry.objects.get_or_create(
            reference_number='INQ-2026-CHIRAK01',
            defaults={
                'listing': listing1,
                'customer_name': 'Samuel Ebongue',
                'customer_phone': '+237 677 88 99 00',
                'customer_email': 'samuel.ebongue@gmail.com',
                'preferred_channel': Inquiry.ContactChannel.WHATSAPP,
                'message': 'Good afternoon. I am interested in this house in Chirak. Is it still available? I would also like to arrange a visit this weekend.',
                'status': Inquiry.Status.NEW,
                'assigned_to': None, # Unassigned for HOD inbox demo
            }
        )

        if inq1_created:
            Appointment.objects.create(
                inquiry=inq1,
                listing=listing1,
                requested_date=datetime.date.today() + datetime.timedelta(days=2),
                requested_time='Morning (08:30 - 11:30)',
                status=Appointment.Status.REQUESTED
            )

        # Assigned inquiry for Coordinator 1
        inq2, inq2_created = Inquiry.objects.get_or_create(
            reference_number='INQ-2026-BONAP02',
            defaults={
                'listing': listing2,
                'customer_name': 'Clarisse Ngo',
                'customer_phone': '+237 699 11 22 33',
                'preferred_channel': Inquiry.ContactChannel.PHONE_CALL,
                'message': 'Hello, does the furnished apartment in Bonapriso include generator fuel in the monthly charge?',
                'status': Inquiry.Status.ASSIGNED,
                'assigned_to': coord1,
                'assigned_by': hod,
                'assigned_at': timezone.now(),
            }
        )

        if inq2_created:
            InquiryMessage.objects.create(
                inquiry=inq2,
                sender=hod,
                message_text="Marcelle, please attend to this inquiry and clarify generator policy for the client.",
                is_internal_note=True
            )

        # Log system setup activity
        ActivityLog.log(
            actor=hod,
            action='SYSTEM_INITIALIZED',
            details="System seed completed with HOD, coordinators, categories, and sample Chirak listings."
        )

        self.stdout.write(self.style.SUCCESS("\n=============================================="))
        self.stdout.write(self.style.SUCCESS("  IMOVEXA PLATFORM INITIALIZED SUCCESSFULLY!  "))
        self.stdout.write(self.style.SUCCESS("=============================================="))
        self.stdout.write("No account passwords are printed by this command.")
        self.stdout.write("Seed coordinator accounts have no login password until an administrator sets one.")
        self.stdout.write("==============================================\n")
