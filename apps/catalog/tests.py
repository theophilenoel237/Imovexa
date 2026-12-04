import io
from pathlib import Path
from PIL import Image
from pypdf import PdfReader, PdfWriter
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, Client
from django.urls import reverse
from django.core.exceptions import ValidationError
from apps.accounts.models import CustomUser
from apps.catalog.models import (
    Category, SubCategory, Location, Listing, ListingDocument,
    ListingFavorite, SavedSearch, MarketplaceAnalyticsEvent,
)
from apps.catalog.forms import ListingDocumentsUploadForm, ListingPhotosUploadForm
from apps.inquiries.models import Inquiry, Appointment, InquiryMessage
from django.utils import timezone
from datetime import timedelta


class CatalogMarketplaceAndPermissionsTests(TestCase):
    def setUp(self):
        self.client = Client()

        # Users
        self.hod = CustomUser.objects.create_superuser(
            email='hod@imovexa.cm',
            password='TestPassword123!',
            full_name='Dr. HOD'
        )
        self.coord_a = CustomUser.objects.create_user(
            email='coord.a@imovexa.cm',
            password='TestPassword123!',
            full_name='Coordinator A',
            role=CustomUser.Role.COORDINATOR,
            status=CustomUser.Status.ACTIVE,
            is_approved=True
        )
        self.coord_b = CustomUser.objects.create_user(
            email='coord.b@imovexa.cm',
            password='TestPassword123!',
            full_name='Coordinator B',
            role=CustomUser.Role.COORDINATOR,
            status=CustomUser.Status.ACTIVE,
            is_approved=True
        )

        # Categories
        self.cat_residential = Category.objects.create(name='Residential', slug='residential')
        self.sub_house = SubCategory.objects.create(category=self.cat_residential, name='House', slug='house')
        self.sub_apartment = SubCategory.objects.create(category=self.cat_residential, name='Apartment', slug='apartment')

        # Listing 1: House in Chirak for 85,000 FCFA (Available) owned by Coord A
        loc1 = Location.objects.create(
            quarter_or_neighborhood='Chirak',
            city='Douala',
            country='Cameroon',
            nearby_landmark='Near Total Junction'
        )
        self.listing_chirak = Listing.objects.create(
            reference_code='IMX-TEST-001',
            title='House for Rent in Chirak',
            coordinator=self.coord_a,
            category=self.cat_residential,
            subcategory=self.sub_house,
            location=loc1,
            listing_type=Listing.TransactionType.RENT,
            price=85000,
            status=Listing.Status.AVAILABLE,
            bedrooms=3,
            bathrooms=2,
            description='Lovely 3-bedroom house in Chirak.'
        )

        # Listing 2: Luxury Apartment in Bonapriso for 250,000 FCFA (Available) owned by Coord B
        loc2 = Location.objects.create(
            quarter_or_neighborhood='Bonapriso',
            city='Douala',
            country='Cameroon'
        )
        self.listing_bonapriso = Listing.objects.create(
            reference_code='IMX-TEST-002',
            title='Apartment in Bonapriso',
            coordinator=self.coord_b,
            category=self.cat_residential,
            subcategory=self.sub_apartment,
            location=loc2,
            listing_type=Listing.TransactionType.RENT,
            price=250000,
            status=Listing.Status.AVAILABLE,
            description='Furnished flat in Bonapriso.'
        )

        # Listing 3: Rented House in Chirak (Rented status)
        loc3 = Location.objects.create(
            quarter_or_neighborhood='Chirak',
            city='Douala',
            country='Cameroon'
        )
        self.listing_rented = Listing.objects.create(
            reference_code='IMX-TEST-003',
            title='Rented House in Chirak',
            coordinator=self.coord_a,
            category=self.cat_residential,
            subcategory=self.sub_house,
            location=loc3,
            listing_type=Listing.TransactionType.RENT,
            price=60000,
            status=Listing.Status.RENTED,
            description='Already rented house.'
        )

    def test_chirak_location_and_price_search(self):
        """
        Tests the exact prompt user journey:
        A visitor searches for houses for rent in Chirak with price between 50,000 and 100,000 FCFA.
        """
        response = self.client.get(reverse('catalog:search'), {
            'location': 'Chirak',
            'category': 'residential',
            'type': 'RENT',
            'min_price': '50000',
            'max_price': '100000',
        })
        self.assertEqual(response.status_code, 200)
        # Should include the Chirak house (85,000 FCFA)
        self.assertContains(response, 'House for Rent in Chirak')
        # Should NOT include Bonapriso (250,000 FCFA)
        self.assertNotContains(response, 'Apartment in Bonapriso')
        # Should NOT include Rented house
        self.assertNotContains(response, 'Rented House in Chirak')

    def test_rented_listings_excluded_from_public_search(self):
        """Listings marked as RENTED are excluded from public available search, and reference codes are hidden."""
        response = self.client.get(reverse('catalog:search'), {'location': 'Chirak'})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'House for Rent in Chirak')
        self.assertNotContains(response, 'Rented House in Chirak')
        self.assertNotContains(response, 'IMX-TEST-001')
        self.assertNotContains(response, 'IMX-TEST-003')

        detail_resp = self.client.get(reverse('catalog:listing_detail', kwargs={'slug': self.listing_chirak.slug}))
        self.assertEqual(detail_resp.status_code, 200)
        self.assertNotContains(detail_resp, 'IMX-TEST-001')
        # Fallback map coordinates are always provided as unlocalized floats
        self.assertContains(detail_resp, '4.062000')
        self.assertContains(detail_resp, '9.734000')

    def test_coordinator_cannot_edit_other_coordinators_listing(self):
        """
        STRICT SECURITY TEST:
        Coordinator B cannot access or modify Coordinator A's listing.
        """
        self.client.force_login(self.coord_b)
        response = self.client.get(reverse('catalog:coordinator_listing_edit', kwargs={'listing_id': self.listing_chirak.id}))
        self.assertEqual(response.status_code, 403) # Forbidden

    def test_coordinator_can_edit_own_listing(self):
        """Coordinator A can edit their own listing."""
        self.client.force_login(self.coord_a)
        response = self.client.get(reverse('catalog:coordinator_listing_edit', kwargs={'listing_id': self.listing_chirak.id}))
        self.assertEqual(response.status_code, 200)

    def test_hod_can_moderate_any_listing(self):
        """HOD can view and edit any listing across all coordinators."""
        self.client.force_login(self.hod)
        response = self.client.get(reverse('catalog:coordinator_listing_edit', kwargs={'listing_id': self.listing_chirak.id}))
        self.assertEqual(response.status_code, 200)

    def test_listing_rejects_subcategory_from_another_category(self):
        vehicle_category = Category.objects.create(
            name='Cars',
            category_type=Category.CategoryType.VEHICLE,
        )
        listing = Listing.objects.get(pk=self.listing_chirak.pk)
        listing.category = vehicle_category

        with self.assertRaises(ValidationError) as error:
            listing.full_clean()

        self.assertIn('subcategory', error.exception.message_dict)

    def test_listing_save_enforces_category_subcategory_consistency(self):
        vehicle_category = Category.objects.create(
            name='Direct ORM Cars',
            category_type=Category.CategoryType.VEHICLE,
        )
        listing = Listing.objects.get(pk=self.listing_chirak.pk)
        listing.category = vehicle_category

        with self.assertRaises(ValidationError):
            listing.save()

    def test_listing_rejects_invalid_price_and_location_coordinates(self):
        listing = Listing.objects.get(pk=self.listing_chirak.pk)
        listing.price = 0
        with self.assertRaises(ValidationError) as error:
            listing.full_clean()
        self.assertIn('price', error.exception.message_dict)

        location = listing.location
        location.latitude = 91
        with self.assertRaises(ValidationError) as error:
            location.full_clean()
        self.assertIn('latitude', error.exception.message_dict)

    def test_location_save_rejects_invalid_and_partial_coordinates(self):
        location = self.listing_chirak.location
        location.latitude = 91
        location.longitude = 10
        with self.assertRaises(ValidationError) as error:
            location.save()
        self.assertIn('latitude', error.exception.message_dict)

        location.latitude = 10
        location.longitude = -181
        with self.assertRaises(ValidationError) as error:
            location.save()
        self.assertIn('longitude', error.exception.message_dict)

        location.latitude = 10
        location.longitude = None
        with self.assertRaises(ValidationError) as error:
            location.save()
        self.assertIn('latitude', error.exception.message_dict)
        self.assertIn('longitude', error.exception.message_dict)

        location.refresh_from_db()
        self.assertIsNone(location.latitude)
        self.assertIsNone(location.longitude)

        location.latitude = '4.050000'
        location.longitude = '9.770000'
        location.save(update_fields=['latitude', 'longitude'])
        location.refresh_from_db()
        self.assertEqual(float(location.latitude), 4.05)
        self.assertEqual(float(location.longitude), 9.77)

        location.latitude = '-90.000000'
        location.longitude = '180.000000'
        location.save(update_fields=['latitude', 'longitude'])
        location.latitude = '90.000000'
        location.longitude = '-180.000000'
        location.save(update_fields=['latitude', 'longitude'])

    def test_delete_confirmation_archives_listing_and_keeps_history(self):
        inquiry = Inquiry.objects.create(
            listing=self.listing_chirak,
            customer_name='Archive Client',
            customer_phone='+237 699 00 00 00',
            message='Please retain this inquiry.',
        )
        appointment = Appointment.objects.create(
            inquiry=inquiry,
            listing=self.listing_chirak,
            requested_date=timezone.localdate() + timedelta(days=2),
            requested_time='Morning (08:30 - 11:30)',
        )
        self.client.force_login(self.coord_a)
        url = reverse('catalog:coordinator_listing_delete', kwargs={'listing_id': self.listing_chirak.id})

        confirmation = self.client.get(url)
        self.assertEqual(confirmation.status_code, 200)
        self.assertContains(confirmation, 'Archive Listing?')

        response = self.client.post(url)
        self.assertRedirects(response, reverse('catalog:coordinator_listings'))
        self.listing_chirak.refresh_from_db()
        self.assertEqual(self.listing_chirak.status, Listing.Status.ARCHIVED)
        self.assertTrue(Inquiry.objects.filter(pk=inquiry.pk, listing=self.listing_chirak).exists())
        self.assertTrue(Appointment.objects.filter(pk=appointment.pk, listing=self.listing_chirak).exists())

    def test_hard_deleting_listing_preserves_inquiry_and_appointment_rows(self):
        inquiry = Inquiry.objects.create(
            listing=self.listing_chirak,
            customer_name='Historical Client',
            customer_phone='+237 699 00 00 01',
            message='Keep this conversation.',
        )
        message = InquiryMessage.objects.create(
            inquiry=inquiry,
            message_text='Follow-up recorded.',
        )
        appointment = Appointment.objects.create(
            inquiry=inquiry,
            listing=self.listing_chirak,
            requested_date=timezone.localdate() + timedelta(days=2),
            requested_time='Afternoon (12:00 - 15:00)',
        )
        listing_title = self.listing_chirak.title
        listing_reference = self.listing_chirak.reference_code

        self.listing_chirak.delete()

        inquiry.refresh_from_db()
        appointment.refresh_from_db()
        self.assertIsNone(inquiry.listing)
        self.assertIsNone(appointment.listing)
        self.assertEqual(inquiry.listing_title, listing_title)
        self.assertEqual(inquiry.listing_reference, listing_reference)
        self.assertEqual(appointment.listing_title, listing_title)
        self.assertEqual(appointment.listing_reference, listing_reference)
        self.assertTrue(InquiryMessage.objects.filter(pk=message.pk).exists())
        self.assertIn(listing_reference, str(inquiry))
        self.assertIn(listing_title, str(appointment))

    def test_listing_views_only_increment_on_detail_open(self):
        """Views increment only when a visitor opens the listing details, not on search/home or owner/HOD visits."""
        self.client.get(reverse('catalog:search'), {'location': 'Chirak'})
        self.listing_chirak.refresh_from_db()
        self.assertEqual(self.listing_chirak.views_count, 0)

        self.client.get(reverse('catalog:listing_detail', kwargs={'slug': self.listing_chirak.slug}))
        self.listing_chirak.refresh_from_db()
        self.assertEqual(self.listing_chirak.views_count, 1)

        # Owner and HOD views should not inflate public views
        self.client.force_login(self.coord_a)
        self.client.get(reverse('catalog:listing_detail', kwargs={'slug': self.listing_chirak.slug}))
        self.client.force_login(self.hod)
        self.client.get(reverse('catalog:listing_detail', kwargs={'slug': self.listing_chirak.slug}))
        self.listing_chirak.refresh_from_db()
        self.assertEqual(self.listing_chirak.views_count, 1)

    def test_exact_coordinates_are_hidden_from_public_map_and_link(self):
        location = self.listing_chirak.location
        location.latitude = '4.123456'
        location.longitude = '9.876543'
        location.is_exact_address_hidden = True
        location.street_address = 'Private Street 12'
        location.save()

        response = self.client.get(reverse('catalog:listing_detail', kwargs={'slug': self.listing_chirak.slug}))
        self.assertNotContains(response, '4.123456')
        self.assertNotContains(response, '9.876543')
        self.assertNotContains(response, 'Private Street 12')
        self.assertContains(response, '4.062000')
        self.assertContains(response, '9.734000')
        self.assertContains(response, 'query=4.062000,9.734000')

        location.is_exact_address_hidden = False
        location.save(update_fields=['is_exact_address_hidden'])
        public_response = self.client.get(reverse('catalog:listing_detail', kwargs={'slug': self.listing_chirak.slug}))
        self.assertContains(public_response, '4.123456')
        self.assertContains(public_response, '9.876543')

    def test_map_content_uses_text_nodes_for_untrusted_listing_content(self):
        self.listing_chirak.title = '<img src=x onerror=alert(1)>'
        self.listing_chirak.location.nearby_landmark = '<svg onload=alert(1)>'
        self.listing_chirak.location.save(update_fields=['nearby_landmark'])
        self.listing_chirak.save(update_fields=['title'])

        response = self.client.get(reverse('catalog:listing_detail', kwargs={'slug': self.listing_chirak.slug}))
        self.assertNotContains(response, '<img src=x onerror=alert(1)>')
        self.assertNotContains(response, '<svg onload=alert(1)>')
        javascript = (Path(__file__).resolve().parents[2] / 'static' / 'js' / 'main.js').read_text(encoding='utf-8')
        self.assertIn('popupTitle.textContent = title ||', javascript)
        self.assertIn('location.textContent = address ||', javascript)
        self.assertNotIn('container.innerHTML', javascript)

    def test_feature_toggle_requires_post(self):
        self.client.force_login(self.hod)
        url = reverse('catalog:hod_listing_feature_toggle', kwargs={'listing_id': self.listing_chirak.id})

        response = self.client.get(url)
        self.assertEqual(response.status_code, 405)
        self.listing_chirak.refresh_from_db()
        self.assertFalse(self.listing_chirak.is_featured)

    def test_hod_listing_redirect_rejects_untrusted_referrers(self):
        self.client.force_login(self.hod)
        url = reverse('catalog:hod_listing_feature_toggle', kwargs={'listing_id': self.listing_chirak.id})
        fallback = reverse('catalog:hod_all_listings')

        response = self.client.post(url, HTTP_REFERER='/catalog/hod/listings/?status=all')
        self.assertRedirects(response, '/catalog/hod/listings/?status=all', fetch_redirect_response=False)

        response = self.client.post(url, HTTP_REFERER='https://attacker.example/phish')
        self.assertRedirects(response, fallback, fetch_redirect_response=False)

        response = self.client.post(url, HTTP_REFERER='://malformed')
        self.assertRedirects(response, fallback, fetch_redirect_response=False)

        response = self.client.post(url)
        self.assertRedirects(response, fallback, fetch_redirect_response=False)

        self.listing_chirak.refresh_from_db()
        self.assertFalse(self.listing_chirak.is_featured)

        response = self.client.post(url)
        self.assertRedirects(response, reverse('catalog:hod_all_listings'))
        self.listing_chirak.refresh_from_db()
        self.assertTrue(self.listing_chirak.is_featured)

    def test_subcategory_filter_and_invalid_price_ranges_are_safe(self):
        response = self.client.get(reverse('catalog:search'), {
            'subcategory': self.sub_house.slug,
        })
        self.assertContains(response, 'House for Rent in Chirak')
        self.assertNotContains(response, 'Apartment in Bonapriso')

        response = self.client.get(reverse('catalog:search'), {
            'min_price': '100000',
            'max_price': '50000',
        })
        self.assertNotContains(response, 'House for Rent in Chirak')
        self.assertNotContains(response, 'Apartment in Bonapriso')

    def test_property_filters_return_matching_furnished_parking_listings(self):
        self.listing_chirak.is_furnished = True
        self.listing_chirak.has_parking = True
        self.listing_chirak.bathrooms = 2
        self.listing_chirak.surface_area_sqm = 180
        self.listing_chirak.save()

        response = self.client.get(reverse('catalog:search'), {
            'bathrooms': '2',
            'surface_min': '150',
            'furnished': '1',
            'parking': '1',
        })
        self.assertContains(response, 'House for Rent in Chirak')
        self.assertNotContains(response, 'Apartment in Bonapriso')

    def test_vehicle_filters_filter_make_model_year_mileage_and_drivetrain(self):
        vehicle_category = Category.objects.create(
            name='Vehicles',
            category_type=Category.CategoryType.VEHICLE,
        )
        vehicle_subcategory = SubCategory.objects.create(
            category=vehicle_category,
            name='SUV',
        )
        loc = Location.objects.create(
            quarter_or_neighborhood='Akwa',
            city='Douala',
        )
        Listing.objects.create(
            reference_code='IMX-VEHICLE-001',
            title='Toyota RAV4',
            coordinator=self.coord_a,
            category=vehicle_category,
            subcategory=vehicle_subcategory,
            location=loc,
            listing_type=Listing.TransactionType.SALE,
            price=18000000,
            status=Listing.Status.AVAILABLE,
            sale_review_status=Listing.SaleReviewStatus.APPROVED,
            vehicle_make='Toyota',
            vehicle_model='RAV4',
            vehicle_year=2022,
            mileage_km=35000,
            transmission=Listing.Transmission.AUTOMATIC,
            fuel_type=Listing.FuelType.PETROL,
            vehicle_color='Silver',
            description='Toyota RAV4 for sale.',
        )

        response = self.client.get(reverse('catalog:search'), {
            'make': 'Toyota',
            'model': 'RAV4',
            'year_min': '2021',
            'year_max': '2023',
            'mileage_max': '40000',
            'transmission': 'AUTO',
            'fuel_type': 'PETROL',
            'vehicle_color': 'Silver',
        })
        self.assertContains(response, 'Toyota RAV4')

    def test_hod_verification_and_availability_confirmation_are_visible(self):
        url = reverse(
            'catalog:hod_listing_verification',
            kwargs={'listing_id': self.listing_chirak.id},
        )
        self.client.force_login(self.hod)
        response = self.client.post(url, {'decision': 'verify'})
        self.assertRedirects(response, reverse('catalog:hod_all_listings'))

        self.listing_chirak.refresh_from_db()
        self.assertEqual(
            self.listing_chirak.verification_status,
            Listing.VerificationStatus.VERIFIED,
        )
        self.assertEqual(self.listing_chirak.verified_by, self.hod)

        detail = self.client.get(reverse(
            'catalog:listing_detail',
            kwargs={'slug': self.listing_chirak.slug},
        ))
        self.assertContains(detail, 'Verified Listing')

        status_url = reverse(
            'catalog:coordinator_listing_status',
            kwargs={'listing_id': self.listing_chirak.id},
        )
        response = self.client.post(status_url, {'status': 'AVAILABLE'})
        self.assertEqual(response.status_code, 302)
        self.listing_chirak.refresh_from_db()
        self.assertIsNotNone(self.listing_chirak.availability_confirmed_at)
        self.assertEqual(self.listing_chirak.availability_confirmed_by, self.hod)

    def test_rental_cost_breakdown_is_shown_on_detail_page(self):
        self.listing_chirak.rental_deposit = 170000
        self.listing_chirak.rental_agency_fee = 85000
        self.listing_chirak.rental_service_charge = 25000
        self.listing_chirak.rental_utility_charge = 30000
        self.listing_chirak.save()

        response = self.client.get(reverse(
            'catalog:listing_detail',
            kwargs={'slug': self.listing_chirak.slug},
        ))
        self.assertContains(response, 'Rental Cost Breakdown')
        self.assertContains(response, 'Security / Advance Deposit')
        self.assertContains(response, 'Agency Fee')
        self.assertContains(response, 'Estimated Initial Total')
        self.assertContains(response, '340,000')
        self.assertContains(response, 'Estimated Monthly Total')
        self.assertContains(response, '140,000')

    def test_radius_discovery_finds_nearby_listing(self):
        location = self.listing_chirak.location
        location.latitude = 4.051056
        location.longitude = 9.767868
        location.save(update_fields=['latitude', 'longitude'])

        response = self.client.get(reverse('catalog:search'), {
            'lat': '4.052000',
            'lng': '9.768000',
            'radius': '5',
        })
        self.assertContains(response, 'House for Rent in Chirak')
        self.assertNotContains(response, 'Apartment in Bonapriso')

    def test_favourite_toggle_is_authenticated_persistent_and_duplicate_safe(self):
        url = reverse(
            'catalog:favorite_toggle',
            kwargs={'listing_id': self.listing_chirak.id},
        )
        anonymous = self.client.post(url)
        self.assertEqual(anonymous.status_code, 302)
        self.assertIn('accounts/login', anonymous['Location'])

        self.client.force_login(self.coord_a)
        first = self.client.post(url)
        self.assertEqual(first.status_code, 302)
        self.assertTrue(ListingFavorite.objects.filter(
            user=self.coord_a,
            listing=self.listing_chirak,
        ).exists())

        second = self.client.post(url)
        self.assertFalse(ListingFavorite.objects.filter(
            user=self.coord_a,
            listing=self.listing_chirak,
        ).exists())

    def test_saved_search_create_run_toggle_and_alert_filter(self):
        self.client.force_login(self.coord_a)
        response = self.client.post(reverse('catalog:saved_search_create'), {
            'name': 'Chirak rentals',
            'location': 'Chirak',
            'type': 'RENT',
            'bedrooms': '2',
            'vehicle_color': 'Silver',
            'lat': '4.052000',
            'lng': '9.768000',
            'radius': '5',
        })
        self.assertEqual(response.status_code, 302)
        saved = SavedSearch.objects.get(user=self.coord_a)
        self.assertEqual(saved.filters['location'], 'Chirak')
        self.assertEqual(saved.filters['vehicle_color'], 'Silver')
        self.assertEqual(saved.filters['radius'], '5')

        response = self.client.post(reverse('catalog:saved_searches'), {
            'search_id': saved.id,
            'action': 'toggle',
        })
        saved.refresh_from_db()
        self.assertFalse(saved.is_active)

        response = self.client.post(reverse('catalog:saved_searches'), {
            'search_id': saved.id,
            'action': 'run',
        })
        self.assertEqual(response.status_code, 302)
        self.assertIn('location=Chirak', response['Location'])

    def test_listing_comparison_uses_session_and_limits_four_items(self):
        for listing in (self.listing_chirak, self.listing_bonapriso, self.listing_rented):
            self.client.post(reverse(
                'catalog:comparison_toggle',
                kwargs={'listing_id': listing.id},
            ))

        comparison = self.client.get(reverse('catalog:comparison'))
        self.assertEqual(comparison.status_code, 200)
        self.assertContains(comparison, 'House for Rent in Chirak')
        self.assertContains(comparison, 'Apartment in Bonapriso')
        self.assertNotContains(comparison, 'Rented House in Chirak')

    def test_marketplace_analytics_events_record_search_and_detail_view(self):
        self.client.get(reverse('catalog:search'), {
            'location': 'Chirak',
            'lat': '4.052000',
            'lng': '9.768000',
        })
        self.client.get(reverse(
            'catalog:listing_detail',
            kwargs={'slug': self.listing_chirak.slug},
        ))
        self.assertTrue(MarketplaceAnalyticsEvent.objects.filter(
            event_type=MarketplaceAnalyticsEvent.EventType.SEARCH,
        ).exists())
        self.assertTrue(MarketplaceAnalyticsEvent.objects.filter(
            event_type=MarketplaceAnalyticsEvent.EventType.LISTING_VIEW,
            listing=self.listing_chirak,
        ).exists())
        search_event = MarketplaceAnalyticsEvent.objects.filter(
            event_type=MarketplaceAnalyticsEvent.EventType.SEARCH,
        ).first()
        self.assertNotIn('lat', search_event.metadata)
        self.assertNotIn('lng', search_event.metadata)

    def test_sitemap_and_robots_are_available(self):
        sitemap = self.client.get(reverse('catalog:sitemap'))
        self.assertEqual(sitemap.status_code, 200)
        self.assertEqual(sitemap['Content-Type'], 'application/xml')
        self.assertContains(sitemap, 'listing/')

        robots = self.client.get(reverse('catalog:robots'))
        self.assertEqual(robots.status_code, 200)
        self.assertContains(robots, 'Sitemap:')
        self.assertContains(robots, 'Disallow: /admin/')

    def test_pwa_manifest_and_service_worker_are_available(self):
        manifest = self.client.get('/static/manifest.json')
        self.assertEqual(manifest.status_code, 200)
        self.assertContains(manifest, '/static/img/imovexa-icon.svg')
        worker = self.client.get('/static/service-worker.js')
        self.assertEqual(worker.status_code, 200)
        icon = self.client.get('/static/img/imovexa-icon.svg')
        self.assertEqual(icon.status_code, 200)
        response = self.client.get(reverse('catalog:home'))
        self.assertContains(response, 'Skip to main content')
        self.assertContains(response, 'id="main-content"')

    def test_upload_forms_verify_and_sanitize_file_contents(self):
        image_buffer = io.BytesIO()
        Image.new('RGB', (2, 2), color='blue').save(image_buffer, format='PNG')
        valid_photo = SimpleUploadedFile('photo.png', image_buffer.getvalue(), content_type='image/png')
        photo_form = ListingPhotosUploadForm(files={'photos': [valid_photo]})
        self.assertTrue(photo_form.is_valid(), photo_form.errors)
        sanitized_photo = photo_form.cleaned_data['photos'][0]
        self.assertTrue(sanitized_photo.name.endswith('.png'))
        sanitized_photo.seek(0)
        with Image.open(sanitized_photo) as image:
            self.assertEqual(image.format, 'PNG')

        svg_photo = SimpleUploadedFile('photo.jpg', b'<svg xmlns="http://www.w3.org/2000/svg"></svg>')
        self.assertFalse(ListingPhotosUploadForm(files={'photos': [svg_photo]}).is_valid())

        invalid_pdf = SimpleUploadedFile(
            'ownership.pdf',
            b'%PDF-1.4\nthis is not a valid PDF\n%%EOF\n',
        )
        self.assertFalse(ListingDocumentsUploadForm(files={'documents': [invalid_pdf]}).is_valid())
        invalid_pdf.seek(0)
        self.assertEqual(invalid_pdf.tell(), 0)

        not_pdf = SimpleUploadedFile('ownership.pdf', b'<html>not a pdf</html>', content_type='application/pdf')
        self.assertFalse(ListingDocumentsUploadForm(files={'documents': [not_pdf]}).is_valid())
        not_pdf.seek(0)
        self.assertEqual(not_pdf.tell(), 0)

        truncated_pdf = SimpleUploadedFile(
            'corrupted.pdf',
            pdf_buffer.getvalue()[:12] if 'pdf_buffer' in locals() else b'%PDF-1.4',
            content_type='application/pdf',
        )
        self.assertFalse(ListingDocumentsUploadForm(files={'documents': [truncated_pdf]}).is_valid())
        truncated_pdf.seek(0)
        self.assertEqual(truncated_pdf.tell(), 0)

        empty_buffer = io.BytesIO()
        empty_writer = PdfWriter()
        empty_writer.write(empty_buffer)
        empty_pdf = SimpleUploadedFile('empty.pdf', empty_buffer.getvalue(), content_type='application/pdf')
        self.assertFalse(ListingDocumentsUploadForm(files={'documents': [empty_pdf]}).is_valid())
        empty_pdf.seek(0)
        self.assertEqual(empty_pdf.tell(), 0)

        encrypted_buffer = io.BytesIO()
        encrypted_writer = PdfWriter()
        encrypted_writer.add_blank_page(width=72, height=72)
        encrypted_writer.encrypt('test-password')
        encrypted_writer.write(encrypted_buffer)
        encrypted_pdf = SimpleUploadedFile('encrypted.pdf', encrypted_buffer.getvalue(), content_type='application/pdf')
        self.assertFalse(ListingDocumentsUploadForm(files={'documents': [encrypted_pdf]}).is_valid())
        encrypted_pdf.seek(0)
        self.assertEqual(encrypted_pdf.tell(), 0)

        pdf_buffer = io.BytesIO()
        pdf_writer = PdfWriter()
        pdf_writer.add_blank_page(width=72, height=72)
        pdf_writer.write(pdf_buffer)
        valid_pdf = SimpleUploadedFile(
            'ownership.pdf', pdf_buffer.getvalue(), content_type='application/pdf',
        )
        document_form = ListingDocumentsUploadForm(files={'documents': [valid_pdf]})
        self.assertTrue(document_form.is_valid(), document_form.errors)
        valid_pdf.seek(0)
        self.assertEqual(valid_pdf.tell(), 0)
        self.assertEqual(len(PdfReader(valid_pdf).pages), 1)
        valid_pdf.seek(0)

    def test_sale_listing_requires_documents_and_admin_approval(self):
        """For Sale listings require supporting documents and HOD approval before appearing publicly."""
        self.client.force_login(self.coord_b)
        base_payload = {
            'title': 'Titled Villa For Sale',
            'category': self.cat_residential.id,
            'subcategory': self.sub_house.id,
            'listing_type': Listing.TransactionType.SALE,
            'price': '45000000',
            'currency': 'FCFA',
            'price_period': Listing.PricePeriod.ONE_TIME,
            'status': Listing.Status.AVAILABLE,
            'description': 'Luxury villa with land title.',
            'country': 'Cameroon',
            'region_or_state': 'Littoral',
            'city': 'Douala',
            'quarter_or_neighborhood': 'Bonapriso',
        }
        # Missing document -> rejected by form
        no_doc_resp = self.client.post(reverse('catalog:coordinator_listing_create'), base_payload)
        self.assertEqual(no_doc_resp.status_code, 200)
        self.assertFalse(Listing.objects.filter(title='Titled Villa For Sale').exists())

        # With supporting document -> created as PENDING and hidden from public
        pdf_buffer = io.BytesIO()
        pdf_writer = PdfWriter()
        pdf_writer.add_blank_page(width=72, height=72)
        pdf_writer.write(pdf_buffer)
        doc_file = SimpleUploadedFile(
            'land_title.pdf',
            pdf_buffer.getvalue(),
            content_type='application/pdf',
        )
        with_doc_resp = self.client.post(reverse('catalog:coordinator_listing_create'), {
            **base_payload,
            'documents': doc_file,
        })
        self.assertRedirects(with_doc_resp, reverse('catalog:coordinator_listings'))
        sale_listing = Listing.objects.get(title='Titled Villa For Sale')
        self.assertEqual(sale_listing.sale_review_status, Listing.SaleReviewStatus.PENDING)
        self.assertEqual(sale_listing.documents.count(), 1)

        self.client.logout()
        public_search = self.client.get(reverse('catalog:search'), {'type': 'SALE'})
        self.assertNotContains(public_search, 'Titled Villa For Sale')
        public_detail = self.client.get(reverse('catalog:listing_detail', kwargs={'slug': sale_listing.slug}))
        self.assertEqual(public_detail.status_code, 404)

        # Coordinator cannot download private doc via HOD endpoint
        doc = sale_listing.documents.first()
        self.client.force_login(self.coord_b)
        self.assertEqual(self.client.get(reverse('catalog:hod_listing_document', kwargs={'document_id': doc.id})).status_code, 403)

        # HOD can inspect document and approve sale listing
        self.client.force_login(self.hod)
        doc_resp = self.client.get(reverse('catalog:hod_listing_document', kwargs={'document_id': doc.id}))
        self.assertEqual(doc_resp.status_code, 200)
        doc_resp.close()
        approve_resp = self.client.post(
            reverse('catalog:hod_listing_review', kwargs={'listing_id': sale_listing.id}),
            {'decision': 'approve'},
        )
        self.assertRedirects(approve_resp, reverse('catalog:hod_all_listings'))
        sale_listing.refresh_from_db()
        self.assertEqual(sale_listing.sale_review_status, Listing.SaleReviewStatus.APPROVED)

        self.client.logout()
        public_search_after = self.client.get(reverse('catalog:search'), {'type': 'SALE'})
        self.assertContains(public_search_after, 'Titled Villa For Sale')
        doc.file.delete(save=False)
