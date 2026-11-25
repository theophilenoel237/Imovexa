from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, Client
from django.urls import reverse
from apps.accounts.models import CustomUser
from apps.catalog.models import Category, SubCategory, Location, Listing, ListingDocument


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
        """Listings marked as RENTED are excluded from public available search."""
        response = self.client.get(reverse('catalog:search'), {'location': 'Chirak'})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'IMX-TEST-001')
        self.assertNotContains(response, 'IMX-TEST-003')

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
        doc_file = SimpleUploadedFile('land_title.pdf', b'%PDF-1.4 fake pdf content', content_type='application/pdf')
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
