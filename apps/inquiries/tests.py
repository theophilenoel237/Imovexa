import datetime
from django.test import TestCase, Client
from django.urls import reverse
from apps.accounts.models import CustomUser
from apps.catalog.models import Category, SubCategory, Location, Listing
from apps.inquiries.models import Inquiry, Appointment


class InquiriesAndAppointmentsWorkflowTests(TestCase):
    def setUp(self):
        self.client = Client()

        self.hod = CustomUser.objects.create_superuser(
            email='hod.inq@imovexa.cm',
            password='TestPassword123!',
            full_name='Dr. HOD Inquiry'
        )
        self.coord = CustomUser.objects.create_user(
            email='coord.staff@imovexa.cm',
            password='TestPassword123!',
            full_name='Marcelle Staff',
            role=CustomUser.Role.COORDINATOR,
            status=CustomUser.Status.ACTIVE,
            is_approved=True
        )

        cat = Category.objects.create(name='Properties', slug='properties')
        sub = SubCategory.objects.create(category=cat, name='House', slug='house')
        loc = Location.objects.create(quarter_or_neighborhood='Chirak', city='Douala')
        self.listing = Listing.objects.create(
            reference_code='IMX-INQ-001',
            title='House for Rent in Chirak',
            coordinator=self.coord,
            category=cat,
            subcategory=sub,
            location=loc,
            price=85000,
            status=Listing.Status.AVAILABLE,
            description='House in Chirak'
        )

    def test_public_visitor_can_submit_inquiry(self):
        """Anonymous visitor can submit an inquiry without creating an account."""
        response = self.client.post(
            reverse('catalog:listing_detail', kwargs={'slug': self.listing.slug}),
            {
                'customer_name': 'Marie Dupont',
                'customer_phone': '+237 670 12 34 56',
                'customer_email': 'marie@example.com',
                'preferred_channel': 'WHATSAPP',
                'message': 'Good afternoon. I am interested in this house in Chirak. Is it still available?',
            }
        )
        self.assertEqual(response.status_code, 302)
        inquiry = Inquiry.objects.get(customer_name='Marie Dupont')
        self.assertEqual(inquiry.listing, self.listing)
        self.assertEqual(inquiry.status, Inquiry.Status.NEW)
        self.assertTrue(inquiry.reference_number.startswith('INQ-'))

    def test_public_visitor_can_request_visit_appointment(self):
        """Visitor checking the visit box creates both Inquiry and Appointment."""
        visit_date = datetime.date.today() + datetime.timedelta(days=3)
        response = self.client.post(
            reverse('catalog:listing_detail', kwargs={'slug': self.listing.slug}),
            {
                'customer_name': 'Jean Paul',
                'customer_phone': '+237 690 98 76 54',
                'preferred_channel': 'CALL',
                'message': 'I want to visit this property.',
                'request_visit': True,
                'visit_date': visit_date.strftime('%Y-%m-%d'),
                'visit_time_slot': 'Morning (08:30 - 11:30)',
            }
        )
        self.assertEqual(response.status_code, 302)
        inquiry = Inquiry.objects.get(customer_name='Jean Paul')
        self.assertTrue(hasattr(inquiry, 'appointment'))
        self.assertEqual(inquiry.appointment.requested_date, visit_date)
        self.assertEqual(inquiry.appointment.status, Appointment.Status.REQUESTED)

    def test_hod_can_assign_inquiry_to_staff(self):
        """HOD assigns an unassigned inquiry to a coordinator/staff member."""
        inquiry = Inquiry.objects.create(
            listing=self.listing,
            customer_name='Client Test',
            customer_phone='+237 600 00 00 00',
            message='Test message',
            status=Inquiry.Status.NEW
        )

        self.client.force_login(self.hod)
        response = self.client.post(
            reverse('inquiries:inquiry_thread', kwargs={'inquiry_id': inquiry.id}),
            {
                'assign_inquiry': '1',
                'assigned_to': self.coord.id,
                'status': 'ASSIGNED',
            }
        )
        self.assertEqual(response.status_code, 302)
        inquiry.refresh_from_db()
        self.assertEqual(inquiry.assigned_to, self.coord)
        self.assertEqual(inquiry.assigned_by, self.hod)
        self.assertEqual(inquiry.status, Inquiry.Status.ASSIGNED)
