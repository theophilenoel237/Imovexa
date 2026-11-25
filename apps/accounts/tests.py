from datetime import timedelta
from django.test import TestCase, Client
from django.urls import reverse
from django.utils import timezone
from apps.accounts.models import CustomUser, PlanSubscription, RegistrationFingerprint, CoordinatorMessage
from apps.catalog.models import Category, SubCategory, Location, Listing
from apps.inquiries.models import Inquiry
from apps.core.models import ActivityLog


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

    def test_hod_can_review_all_account_roles_and_filter(self):
        """HOD can view and review all created accounts including coordinators and staff agents."""
        staff_agent = CustomUser.objects.create_user(
            email='agent.staff@imovexa.cm',
            password='TestPassword123!',
            full_name='Agent Support',
            role=CustomUser.Role.STAFF,
            status=CustomUser.Status.ACTIVE,
            is_approved=True,
        )
        self.client.force_login(self.hod)
        response = self.client.get(reverse('accounts:hod_accounts_list'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.coord_approved.email)
        self.assertContains(response, staff_agent.email)

        detail_resp = self.client.get(reverse('accounts:hod_account_detail', kwargs={'user_id': staff_agent.id}))
        self.assertEqual(detail_resp.status_code, 200)
        self.assertContains(detail_resp, staff_agent.full_name)

    def test_free_trial_limits_and_expiration_restrictions(self):
        """New coordinator gets 28-day free trial with max 2 listings; after expiry dashboard is read-only and phone numbers hidden."""
        cat = Category.objects.create(name='Residential', slug='residential')
        sub = SubCategory.objects.create(category=cat, name='House', slug='house')
        for idx in range(2):
            loc = Location.objects.create(quarter_or_neighborhood=f'Q{idx}', city='Douala')
            Listing.objects.create(
                title=f'Listing {idx}',
                coordinator=self.coord_approved,
                category=cat,
                subcategory=sub,
                location=loc,
                price=50000,
                description='Test',
            )
        self.assertEqual(self.coord_approved.listing_limit, 2)
        self.assertFalse(self.coord_approved.can_add_listing)

        self.client.force_login(self.coord_approved)
        create_resp = self.client.get(reverse('catalog:coordinator_listing_create'))
        self.assertRedirects(create_resp, reverse('accounts:subscriptions'))

        # Create an inquiry with phone number, then expire the 28-day trial
        first_listing = self.coord_approved.listings.first()
        inq = Inquiry.objects.create(
            listing=first_listing,
            customer_name='Secret Client',
            customer_phone='+237 699 88 77 66',
            message='Interested in viewing',
            assigned_to=self.coord_approved,
            status=Inquiry.Status.ASSIGNED,
        )
        self.coord_approved.trial_started_at = timezone.now() - timedelta(days=29)
        self.coord_approved.save(update_fields=['trial_started_at'])

        self.assertFalse(self.coord_approved.can_manage_listings)
        dash_resp = self.client.get(reverse('dashboard:coordinator_dashboard'))
        self.assertEqual(dash_resp.status_code, 200)
        self.assertContains(dash_resp, '1 active customer message')
        self.assertNotContains(dash_resp, '+237 699 88 77 66')

        edit_resp = self.client.get(reverse('catalog:coordinator_listing_edit', kwargs={'listing_id': first_listing.id}))
        self.assertRedirects(edit_resp, reverse('accounts:subscriptions'))
        inbox_resp = self.client.get(reverse('inquiries:coordinator_inbox'))
        self.assertRedirects(inbox_resp, reverse('dashboard:coordinator_dashboard'))
        thread_resp = self.client.get(reverse('inquiries:inquiry_thread', kwargs={'inquiry_id': inq.id}))
        self.assertRedirects(thread_resp, reverse('dashboard:coordinator_dashboard'))

    def test_paid_subscription_plans_activation_and_expiry(self):
        """Standard (2000/10), VIP (5000/Unlimited), and Annual (35000/Unlimited) plans activate and expire properly."""
        self.coord_approved.trial_started_at = timezone.now() - timedelta(days=30)
        self.coord_approved.save(update_fields=['trial_started_at'])
        self.assertFalse(self.coord_approved.can_manage_listings)

        self.client.force_login(self.coord_approved)
        resp = self.client.post(reverse('accounts:subscriptions'), {
            'plan': PlanSubscription.Plan.STANDARD,
            'payment_method': PlanSubscription.PaymentMethod.MTN_MOMO,
            'payment_reference': 'MOMO-123456',
        })
        self.assertRedirects(resp, reverse('accounts:subscriptions'))
        sub = PlanSubscription.objects.get(payment_reference='MOMO-123456')
        self.assertEqual(sub.amount, 2000)
        self.assertEqual(sub.listing_limit, 10)

        self.client.force_login(self.hod)
        verify_resp = self.client.post(reverse('accounts:hod_subscriptions'), {
            'subscription_id': sub.id,
            'action': 'verify',
        })
        self.assertRedirects(verify_resp, reverse('accounts:hod_subscriptions'))
        sub.refresh_from_db()
        self.assertEqual(sub.status, PlanSubscription.Status.ACTIVE)
        self.coord_approved.refresh_from_db()
        self.assertTrue(self.coord_approved.can_manage_listings)
        self.assertEqual(self.coord_approved.listing_limit, 10)

        # Verify VIP and Annual pricing & limits
        vip = PlanSubscription(coordinator=self.coord_approved, plan=PlanSubscription.Plan.VIP, payment_method='OTHER', payment_reference='VIP-1', amount=5000)
        annual = PlanSubscription(coordinator=self.coord_approved, plan=PlanSubscription.Plan.ANNUAL, payment_method='OTHER', payment_reference='ANN-1', amount=35000)
        self.assertEqual(vip.price, 5000)
        self.assertIsNone(vip.listing_limit)
        self.assertEqual(annual.price, 35000)
        self.assertIsNone(annual.listing_limit)
        self.assertEqual(annual.term_days, 365)

        # Expire active subscription -> restrictions apply again
        sub.ends_at = timezone.now() - timedelta(minutes=1)
        sub.save(update_fields=['ends_at'])
        self.assertFalse(self.coord_approved.can_manage_listings)

    def test_duplicate_ip_fingerprint_persists_after_deletion(self):
        """Repeat registration from same IP after account deletion creates fingerprint match and alerts HOD."""
        reg_payload = {
            'full_name': 'Repeat Candidate',
            'email': 'repeat1@imovexa.cm',
            'phone_number': '+237 670 00 00 01',
            'whatsapp_number': '',
            'agency_name': 'Alpha',
            'bio': '',
            'password': 'CandidatePass2026!',
            'confirm_password': 'CandidatePass2026!',
        }
        self.client.post(reverse('accounts:register'), reg_payload, REMOTE_ADDR='198.51.100.42')
        first = CustomUser.objects.get(email='repeat1@imovexa.cm')
        first.delete()

        reg_payload['email'] = 'repeat2@imovexa.cm'
        self.client.post(reverse('accounts:register'), reg_payload, REMOTE_ADDR='198.51.100.42')
        second = CustomUser.objects.get(email='repeat2@imovexa.cm')

        self.assertEqual(RegistrationFingerprint.objects.filter(ip_hash=second.registration_ip_hash).count(), 2)
        self.assertTrue(ActivityLog.objects.filter(action='DUPLICATE_IP_REGISTRATION').exists())

        self.client.force_login(self.hod)
        detail = self.client.get(reverse('accounts:hod_account_detail', kwargs={'user_id': second.id}))
        self.assertContains(detail, 'Duplicate IP Alert')

    def test_admin_and_coordinator_direct_communication_works_even_when_expired(self):
        """Coordinators (even expired) and HOD can communicate directly through the app."""
        self.coord_approved.trial_started_at = timezone.now() - timedelta(days=40)
        self.coord_approved.save(update_fields=['trial_started_at'])

        self.client.force_login(self.coord_approved)
        resp = self.client.post(reverse('accounts:my_communication'), {
            'message_text': 'Please verify my MTN MoMo payment reference.',
        })
        self.assertRedirects(resp, reverse('accounts:my_communication'))
        self.assertEqual(CoordinatorMessage.objects.count(), 1)

        self.client.force_login(self.hod)
        list_resp = self.client.get(reverse('accounts:hod_communications_list'))
        self.assertContains(list_resp, self.coord_approved.full_name)

        reply_resp = self.client.post(
            reverse('accounts:coordinator_communication', kwargs={'user_id': self.coord_approved.id}),
            {'message_text': 'Verified! Your plan is now active.'},
        )
        self.assertRedirects(
            reply_resp,
            reverse('accounts:coordinator_communication', kwargs={'user_id': self.coord_approved.id}),
        )
        self.assertEqual(CoordinatorMessage.objects.count(), 2)
