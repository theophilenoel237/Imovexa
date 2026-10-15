from django.test import TestCase, Client
from django.urls import reverse
from apps.accounts.models import CustomUser


class AccountsAuthenticationAndPermissionsTests(TestCase):
    def setUp(self):
        self.client = Client()
        # Create HOD user
        self.hod = CustomUser.objects.create_superuser(
            email='hod.test@imovexa.cm',
            password='TestPassword123!',
            full_name='Dr. HOD Test'
        )

        # Create Approved Coordinator
        self.coord_approved = CustomUser.objects.create_user(
            email='coord.approved@imovexa.cm',
            password='TestPassword123!',
            full_name='Marcelle Active',
            role=CustomUser.Role.COORDINATOR,
            status=CustomUser.Status.ACTIVE,
            is_approved=True
        )

        # Create Pending Coordinator
        self.coord_pending = CustomUser.objects.create_user(
            email='coord.pending@imovexa.cm',
            password='TestPassword123!',
            full_name='Brenda Pending',
            role=CustomUser.Role.COORDINATOR,
            status=CustomUser.Status.PENDING_APPROVAL,
            is_approved=False
        )

    def test_coordinator_registration_creates_pending_account(self):
        """Registering as coordinator creates an account with PENDING status and is_approved=False."""
        response = self.client.post(reverse('accounts:register'), {
            'full_name': 'New Candidate',
            'email': 'candidate@imovexa.cm',
            'phone_number': '+237 670 99 88 77',
            'whatsapp_number': '+237 670 99 88 77',
            'agency_name': 'Douala Real Estate',
            'bio': 'Experienced property manager.',
            'password': 'CandidatePass2026!',
            'confirm_password': 'CandidatePass2026!',
        })
        self.assertEqual(response.status_code, 302)
        new_user = CustomUser.objects.get(email='candidate@imovexa.cm')
        self.assertEqual(new_user.role, CustomUser.Role.COORDINATOR)
        self.assertEqual(new_user.status, CustomUser.Status.PENDING_APPROVAL)
        self.assertFalse(new_user.is_approved)

    def test_pending_coordinator_cannot_login(self):
        """Coordinators pending approval cannot log in."""
        response = self.client.post(reverse('accounts:login'), {
            'email': 'coord.pending@imovexa.cm',
            'password': 'TestPassword123!',
        })
        self.assertEqual(response.status_code, 200) # Form re-rendered with validation error
        self.assertContains(response, "pending approval")

    def test_approved_coordinator_can_login(self):
        """Approved coordinator can successfully log in."""
        response = self.client.post(reverse('accounts:login'), {
            'email': 'coord.approved@imovexa.cm',
            'password': 'TestPassword123!',
        })
        self.assertEqual(response.status_code, 302) # Redirect to coordinator dashboard

    def test_hod_can_approve_coordinator(self):
        """HOD can review and approve a pending coordinator."""
        self.client.force_login(self.hod)
        response = self.client.post(
            reverse('accounts:hod_coordinator_detail', kwargs={'user_id': self.coord_pending.id}),
            {'action': 'approve', 'reason': 'Verified professional credentials.'}
        )
        self.assertEqual(response.status_code, 302)
        self.coord_pending.refresh_from_db()
        self.assertTrue(self.coord_pending.is_approved)
        self.assertEqual(self.coord_pending.status, CustomUser.Status.ACTIVE)
        self.assertEqual(self.coord_pending.approved_by, self.hod)

    def test_coordinator_cannot_access_hod_area(self):
        """A coordinator attempting to access HOD pages receives 403 PermissionDenied."""
        self.client.force_login(self.coord_approved)
        response = self.client.get(reverse('accounts:hod_coordinators_list'))
        self.assertEqual(response.status_code, 403)
