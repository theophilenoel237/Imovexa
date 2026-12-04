import datetime

from django.test import Client, TestCase
from django.urls import reverse

from apps.accounts.models import CustomUser
from apps.inquiries.models import Appointment, Inquiry
from apps.core.models import SupportRequest


class SupportStaffDashboardTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.staff = CustomUser.objects.create_user(
            email='support.dashboard@imovexa.cm',
            password='TestPassword123!',
            full_name='Support Agent',
            role=CustomUser.Role.STAFF,
            status=CustomUser.Status.ACTIVE,
        )
        self.other_staff = CustomUser.objects.create_user(
            email='other.support@imovexa.cm',
            password='TestPassword123!',
            full_name='Other Agent',
            role=CustomUser.Role.STAFF,
            status=CustomUser.Status.ACTIVE,
        )
        self.assigned_inquiry = Inquiry.objects.create(
            customer_name='Assigned Customer',
            customer_phone='+237 670 00 00 01',
            message='Please call me about my visit.',
            assigned_to=self.staff,
            status=Inquiry.Status.ASSIGNED,
        )
        Inquiry.objects.create(
            customer_name='Other Customer',
            customer_phone='+237 670 00 00 02',
            message='This belongs to another staff member.',
            assigned_to=self.other_staff,
            status=Inquiry.Status.ASSIGNED,
        )
        Appointment.objects.create(
            inquiry=self.assigned_inquiry,
            requested_date=datetime.date.today() + datetime.timedelta(days=2),
            requested_time='Morning (08:30 - 11:30)',
            status=Appointment.Status.REQUESTED,
        )
        SupportRequest.objects.create(
            name='General Contact',
            email='general@example.com',
            subject='Account help',
            message='I need help with my account.',
        )

    def test_support_staff_dashboard_is_scoped_to_assignments_and_tracks_visits(self):
        self.client.force_login(self.staff)
        response = self.client.get(reverse('dashboard:staff_dashboard'))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['assigned_inquiries_count'], 1)
        self.assertEqual(response.context['open_inquiries_count'], 1)
        self.assertEqual(response.context['appointments_needing_attention'], 1)
        self.assertEqual(
            list(response.context['recent_inquiries'].values_list('id', flat=True)),
            [self.assigned_inquiry.id],
        )
        self.assertContains(response, 'Assigned Customer')
        self.assertNotContains(response, 'Other Customer')
        self.assertContains(response, 'General Support Requests')
        self.assertContains(response, 'General Contact')

    def test_dashboard_home_routes_active_support_staff_to_their_workspace(self):
        self.client.force_login(self.staff)
        response = self.client.get(reverse('dashboard:home'))
        self.assertRedirects(response, reverse('dashboard:staff_dashboard'))

    def test_support_request_can_be_assigned_and_resolved_by_support_staff(self):
        support_request = SupportRequest.objects.create(
            name='Follow-up Customer',
            email='followup@example.com',
            phone='+237 670 00 00 03',
            subject='Listing issue',
            message='Please follow up.',
        )
        detail_url = reverse('core:support_request_detail', kwargs={'request_id': support_request.id})
        self.client.force_login(self.staff)

        detail = self.client.get(detail_url)
        self.assertEqual(detail.status_code, 200)
        assigned = self.client.post(detail_url, {'action': 'assign'})
        self.assertRedirects(assigned, detail_url)
        support_request.refresh_from_db()
        self.assertEqual(support_request.assigned_to, self.staff)
        self.assertEqual(support_request.status, SupportRequest.Status.IN_PROGRESS)

        resolved = self.client.post(detail_url, {'action': 'resolve'})
        self.assertRedirects(resolved, detail_url)
        support_request.refresh_from_db()
        self.assertEqual(support_request.status, SupportRequest.Status.RESOLVED)

        self.client.force_login(self.other_staff)
        self.assertEqual(self.client.get(detail_url).status_code, 403)

    def test_staff_dashboard_is_not_available_to_coordinators(self):
        coordinator = CustomUser.objects.create_user(
            email='coordinator.dashboard@imovexa.cm',
            password='TestPassword123!',
            full_name='Coordinator',
            role=CustomUser.Role.COORDINATOR,
            status=CustomUser.Status.ACTIVE,
            is_approved=True,
        )
        self.client.force_login(coordinator)
        self.assertEqual(self.client.get(reverse('dashboard:staff_dashboard')).status_code, 403)

# Create your tests here.
