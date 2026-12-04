from io import StringIO
from datetime import timedelta

from django.core import mail
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone

from apps.accounts.models import CustomUser
from apps.catalog.models import Category, Listing, Location, SavedSearch, SubCategory


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class SavedSearchAlertCommandTests(TestCase):
    def setUp(self):
        self.user = CustomUser.objects.create_user(
            email='alerts@example.com',
            password='TestPassword123!',
            full_name='Alert User',
            role=CustomUser.Role.COORDINATOR,
            status=CustomUser.Status.ACTIVE,
            is_approved=True,
        )
        self.property_category = Category.objects.create(
            name='Residential',
            slug='residential',
        )
        self.house = SubCategory.objects.create(
            category=self.property_category,
            name='House',
            slug='house',
        )
        self.vehicle_category = Category.objects.create(
            name='Vehicles',
            slug='vehicles',
            category_type=Category.CategoryType.VEHICLE,
        )
        self.car = SubCategory.objects.create(
            category=self.vehicle_category,
            name='Car',
            slug='car',
        )

    def make_location(self, neighborhood, latitude=None, longitude=None, city='Douala'):
        return Location.objects.create(
            quarter_or_neighborhood=neighborhood,
            city=city,
            nearby_landmark='Central Market',
            latitude=latitude,
            longitude=longitude,
        )

    def make_listing(self, title, *, category=None, subcategory=None, location=None, **fields):
        category = category or self.property_category
        subcategory = subcategory or self.house
        location = location or self.make_location('Bonapriso')
        defaults = {
            'reference_code': f'ALERT-{Listing.objects.count()}-{title[:8]}',
            'title': title,
            'description': 'A listing for saved search testing.',
            'coordinator': self.user,
            'category': category,
            'subcategory': subcategory,
            'location': location,
            'price': 80000,
            'status': Listing.Status.AVAILABLE,
            'listing_type': Listing.TransactionType.RENT,
        }
        defaults.update(fields)
        return Listing.objects.create(**defaults)

    def make_saved_search(self, filters, name='Test alert'):
        return SavedSearch.objects.create(
            user=self.user,
            name=name,
            filters=filters,
            created_at=timezone.now() - timedelta(days=1),
        )

    def run_alerts(self):
        output = StringIO()
        call_command('send_saved_search_alerts', stdout=output)
        return output.getvalue()

    def test_property_alert_applies_property_and_general_search_filters(self):
        self.make_saved_search({
            'q': 'Furnished house',
            'location': 'Bonapriso',
            'city': 'Douala',
            'category': 'residential',
            'subcategory': 'house',
            'type': 'RENT',
            'min_price': '50000',
            'max_price': '100000',
            'bedrooms': '2',
            'bathrooms': '1',
            'furnished': '1',
            'parking': '1',
            'surface_min': '90',
            'verified': '1',
        })
        self.make_listing(
            'Furnished house',
            location=self.make_location('Bonapriso'),
            bedrooms=3,
            bathrooms=2,
            is_furnished=True,
            has_parking=True,
            surface_area_sqm=120,
            verification_status=Listing.VerificationStatus.VERIFIED,
        )
        self.make_listing(
            'Furnished house no parking',
            location=self.make_location('Bonapriso'),
            bedrooms=3,
            bathrooms=2,
            is_furnished=True,
            has_parking=False,
            surface_area_sqm=120,
            verification_status=Listing.VerificationStatus.VERIFIED,
        )
        self.make_listing(
            'Unfurnished house',
            location=self.make_location('Bonapriso'),
            bedrooms=3,
            bathrooms=2,
            is_furnished=False,
            has_parking=True,
            surface_area_sqm=120,
            verification_status=Listing.VerificationStatus.VERIFIED,
        )
        self.make_listing(
            'Small furnished house',
            location=self.make_location('Bonapriso'),
            bedrooms=3,
            bathrooms=2,
            is_furnished=True,
            has_parking=True,
            surface_area_sqm=70,
            verification_status=Listing.VerificationStatus.VERIFIED,
        )
        base_property_fields = {
            'bedrooms': 3,
            'bathrooms': 2,
            'is_furnished': True,
            'has_parking': True,
            'surface_area_sqm': 120,
            'verification_status': Listing.VerificationStatus.VERIFIED,
        }
        for title, changes in (
            ('Furnished house too cheap', {'price': 40000}),
            ('Furnished house too expensive', {'price': 120000}),
            ('Furnished house with one bedroom', {'bedrooms': 1}),
            ('Furnished house without bathroom', {'bathrooms': 0}),
            ('Furnished house for sale', {
                'listing_type': Listing.TransactionType.SALE,
                'sale_review_status': Listing.SaleReviewStatus.APPROVED,
            }),
        ):
            self.make_listing(
                title,
                location=self.make_location('Bonapriso'),
                **{**base_property_fields, **changes},
            )

        self.run_alerts()

        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('Furnished house:', mail.outbox[0].body)
        self.assertNotIn('Furnished house no parking', mail.outbox[0].body)
        self.assertNotIn('Unfurnished house', mail.outbox[0].body)
        self.assertNotIn('Small furnished house', mail.outbox[0].body)
        self.assertNotIn('too cheap', mail.outbox[0].body)
        self.assertNotIn('too expensive', mail.outbox[0].body)
        self.assertNotIn('one bedroom', mail.outbox[0].body)
        self.assertNotIn('without bathroom', mail.outbox[0].body)
        self.assertNotIn('for sale', mail.outbox[0].body)

        self.run_alerts()
        self.assertEqual(len(mail.outbox), 1)

    def test_vehicle_alert_applies_all_vehicle_filters(self):
        self.make_saved_search({
            'category': 'vehicles',
            'subcategory': 'car',
            'make': 'Toyota',
            'model': 'Corolla',
            'year_min': '2020',
            'year_max': '2023',
            'mileage_max': '60000',
            'transmission': Listing.Transmission.AUTOMATIC,
            'fuel_type': Listing.FuelType.PETROL,
            'vehicle_color': 'blue',
        })
        vehicle_fields = {
            'category': self.vehicle_category,
            'subcategory': self.car,
            'vehicle_make': 'Toyota',
            'vehicle_model': 'Corolla',
            'vehicle_year': 2021,
            'mileage_km': 45000,
            'transmission': Listing.Transmission.AUTOMATIC,
            'fuel_type': Listing.FuelType.PETROL,
            'vehicle_color': 'Blue',
        }
        self.make_listing('Blue Corolla', **vehicle_fields)
        self.make_listing(
            'Black Corolla',
            **{**vehicle_fields, 'vehicle_color': 'Black'},
        )
        for title, changes in (
            ('Honda Corolla', {'vehicle_make': 'Honda'}),
            ('Blue Yaris', {'vehicle_model': 'Yaris'}),
            ('Old Corolla', {'vehicle_year': 2018}),
            ('New Corolla', {'vehicle_year': 2024}),
            ('High Mileage Corolla', {'mileage_km': 70000}),
            ('Manual Corolla', {'transmission': Listing.Transmission.MANUAL}),
            ('Diesel Corolla', {'fuel_type': Listing.FuelType.DIESEL}),
        ):
            self.make_listing(
                title,
                **{**vehicle_fields, **changes},
            )

        self.run_alerts()

        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('Blue Corolla:', mail.outbox[0].body)
        for title in (
            'Black Corolla',
            'Honda Corolla',
            'Blue Yaris',
            'Old Corolla',
            'New Corolla',
            'High Mileage Corolla',
            'Manual Corolla',
            'Diesel Corolla',
        ):
            self.assertNotIn(title, mail.outbox[0].body)

    def test_location_alert_applies_text_location_and_radius(self):
        self.make_saved_search({
            'location': 'Bonapriso',
            'city': 'Douala',
            'lat': '4.05',
            'lng': '9.77',
            'radius': '5',
        })
        self.make_listing(
            'Nearby home',
            location=self.make_location('Bonapriso', '4.051', '9.771'),
        )
        self.make_listing(
            'Distant home',
            location=self.make_location('Bonapriso', '4.10', '9.77'),
        )
        self.make_listing(
            'Wrong city home',
            location=self.make_location(
                'Bonapriso',
                '4.051',
                '9.771',
                city='Yaounde',
            ),
        )

        self.run_alerts()

        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('Nearby home:', mail.outbox[0].body)
        self.assertNotIn('Distant home', mail.outbox[0].body)
        self.assertNotIn('Wrong city home', mail.outbox[0].body)

    def test_malformed_saved_search_is_skipped_without_sending_broad_alert(self):
        saved = self.make_saved_search({'min_price': 'not-a-number'})
        invalid_coordinates = self.make_saved_search({
            'lat': '91',
            'lng': '9',
        }, name='Invalid coordinates')
        malformed_filters = self.make_saved_search(
            ['not', 'a', 'filter object'],
            name='Malformed filters',
        )
        self.make_listing('Should not be emailed')

        output = self.run_alerts()

        self.assertEqual(mail.outbox, [])
        self.assertIn('Sent 0 saved-search alert(s).', output)
        saved.refresh_from_db()
        invalid_coordinates.refresh_from_db()
        malformed_filters.refresh_from_db()
        self.assertIsNone(saved.last_alert_at)
        self.assertIsNone(invalid_coordinates.last_alert_at)
        self.assertIsNone(malformed_filters.last_alert_at)

    def test_overlapping_saved_searches_do_not_send_the_same_listing_twice(self):
        first = self.make_saved_search(
            {'category': 'residential'},
            name='All residential',
        )
        second = self.make_saved_search(
            {'city': 'Douala'},
            name='Douala listings',
        )
        self.make_listing(
            'Matching listing',
            location=self.make_location('Bonapriso'),
        )

        output = self.run_alerts()

        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('Matching listing:', mail.outbox[0].body)
        self.assertIn('Sent 1 saved-search alert(s).', output)
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertIsNotNone(first.last_alert_at)
        self.assertIsNotNone(second.last_alert_at)

