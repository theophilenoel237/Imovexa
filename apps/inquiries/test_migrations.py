import datetime

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase
from django.utils import timezone
from apps.accounts.models import CustomUser
from apps.catalog.models import Category, Listing, Location, SubCategory


class InquiryListingSnapshotMigrationTests(TransactionTestCase):
    migrate_from = [('inquiries', '0002_customerrating')]
    migrate_to = [('inquiries', '0003_appointment_listing_reference_and_more')]

    def setUp(self):
        super().setUp()
        self.addCleanup(self.restore_latest_schema)
        executor = MigrationExecutor(connection)
        executor.migrate(self.migrate_from)
        old_apps = executor.loader.project_state(self.migrate_from).apps

        Inquiry = old_apps.get_model('inquiries', 'Inquiry')
        Appointment = old_apps.get_model('inquiries', 'Appointment')

        user = CustomUser.objects.create_user(
            email='snapshot-migration@imovexa.cm',
            full_name='Snapshot Migration',
            password='TestPassword123!',
        )
        category = Category.objects.create(name='Migration Homes')
        subcategory = SubCategory.objects.create(
            category=category,
            name='Migration House',
            slug='migration-house',
        )
        location = Location.objects.create(
            quarter_or_neighborhood='Migration Quarter',
            city='Douala',
        )
        listing = Listing.objects.create(
            reference_code='IMX-MIGRATION-01',
            title='Historical Migration Listing',
            description='Listing used to verify snapshot backfill.',
            coordinator=user,
            category=category,
            subcategory=subcategory,
            location=location,
            price=50000,
        )
        inquiry = Inquiry.objects.create(
            reference_number='INQ-MIGRATION-01',
            listing_id=listing.pk,
            customer_name='Migration Client',
            customer_phone='+237 600 00 00 01',
            message='Historical inquiry.',
        )
        Appointment.objects.create(
            inquiry_id=inquiry.pk,
            listing_id=listing.pk,
            requested_date=timezone.localdate() + datetime.timedelta(days=2),
            requested_time='Morning',
        )

        executor = MigrationExecutor(connection)
        executor.migrate(self.migrate_to)
        self.new_apps = MigrationExecutor(connection).loader.project_state(self.migrate_to).apps

    def restore_latest_schema(self):
        executor = MigrationExecutor(connection)
        executor.migrate(executor.loader.graph.leaf_nodes())

    def test_existing_inquiry_and_appointment_snapshots_are_backfilled(self):
        migrated_inquiry = self.new_apps.get_model('inquiries', 'Inquiry').objects.get(
            reference_number='INQ-MIGRATION-01',
        )
        migrated_appointment = self.new_apps.get_model('inquiries', 'Appointment').objects.get(
            inquiry_id=migrated_inquiry.pk,
        )
        self.assertEqual(migrated_inquiry.listing_reference, 'IMX-MIGRATION-01')
        self.assertEqual(migrated_inquiry.listing_title, 'Historical Migration Listing')
        self.assertEqual(migrated_appointment.listing_reference, 'IMX-MIGRATION-01')
        self.assertEqual(migrated_appointment.listing_title, 'Historical Migration Listing')
