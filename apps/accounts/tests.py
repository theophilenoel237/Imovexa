from datetime import timedelta
from unittest.mock import patch
from django.core.management import call_command
from django.core.management.base import CommandError
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.test import TestCase, Client, override_settings
from django.urls import reverse
from django.utils import timezone
from apps.accounts.models import CustomUser, PlanSubscription, RegistrationFingerprint, CoordinatorMessage
from apps.catalog.models import Category, SubCategory, Location, Listing
from apps.inquiries.models import Inquiry
from apps.core.models import ActivityLog
from apps.accounts.forms import CoordinatorApprovalActionForm


class AccountsAuthenticationAndPermissionsTests(TestCase):
    def setUp(self):
        cache.clear()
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
        """Registering as coordinator immediately activates and approves the account without HOD approval."""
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
        self.assertRedirects(response, reverse('dashboard:coordinator_dashboard'))
        new_user = CustomUser.objects.get(email='candidate@imovexa.cm')
        self.assertEqual(new_user.role, CustomUser.Role.COORDINATOR)
        self.assertEqual(new_user.status, CustomUser.Status.ACTIVE)
        self.assertTrue(new_user.is_approved)
        self.assertIsNotNone(new_user.trial_started_at)

    def test_navigation_and_hod_contact_and_profile_access(self):
        """Verify dashboard vs public navbar links, profile sign-out, and HOD WhatsApp/call links."""
        # HOD sees WhatsApp and Call links for coordinator
        self.coord_approved.phone_number = '+237 677 00 11 22'
        self.coord_approved.whatsapp_number = '+237 677 00 11 22'
        self.coord_approved.save(update_fields=['phone_number', 'whatsapp_number'])

        self.client.force_login(self.hod)
        detail_resp = self.client.get(reverse('accounts:hod_coordinator_detail', kwargs={'user_id': self.coord_approved.id}))
        self.assertContains(detail_resp, 'https://wa.me/237677001122')
        self.assertContains(detail_resp, 'tel:+237 677 00 11 22')

        # HOD on dashboard should not see public nav links (For Rent, For Sale, Vehicles, About Us) in header
        import re
        hod_dash = self.client.get(reverse('dashboard:hod_dashboard'))
        hod_dash_header = re.search(r'<header>.*?</header>', hod_dash.content.decode(), re.DOTALL).group(0)
        self.assertNotIn('?type=RENT', hod_dash_header)
        self.assertNotIn('?type=SALE', hod_dash_header)
        self.assertNotIn('?category=vehicles', hod_dash_header)
        self.assertNotIn(reverse('core:about'), hod_dash_header)

        # HOD on public homepage sees public nav links + Dashboard + Profile icon in header
        hod_home = self.client.get(reverse('catalog:home'))
        hod_home_header = re.search(r'<header>.*?</header>', hod_home.content.decode(), re.DOTALL).group(0)
        self.assertIn('?type=RENT', hod_home_header)
        self.assertIn('?type=SALE', hod_home_header)
        self.assertIn('?category=vehicles', hod_home_header)
        self.assertIn(reverse('core:about'), hod_home_header)
        self.assertIn(reverse('dashboard:hod_dashboard'), hod_home_header)
        self.assertIn(reverse('accounts:profile'), hod_home_header)
        self.assertNotIn('HOD Command Center', hod_home_header)

        # Coordinator on dashboard should not see public nav links or account name in header
        self.client.force_login(self.coord_approved)
        coord_dash = self.client.get(reverse('dashboard:coordinator_dashboard'))
        coord_dash_header = re.search(r'<header>.*?</header>', coord_dash.content.decode(), re.DOTALL).group(0)
        self.assertNotIn('?type=RENT', coord_dash_header)
        self.assertNotIn(self.coord_approved.full_name, coord_dash_header)
        self.assertIn(reverse('accounts:profile'), coord_dash_header)

        # Coordinator profile page has Sign Out button
        profile_resp = self.client.get(reverse('accounts:profile'))
        self.assertContains(profile_resp, reverse('accounts:logout'))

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

    def test_login_rejects_external_redirect_and_allows_local_redirect(self):
        response = self.client.post(
            reverse('accounts:login') + '?next=https://attacker.example/',
            {'email': self.coord_approved.email, 'password': 'TestPassword123!'},
        )
        self.assertRedirects(response, reverse('dashboard:coordinator_dashboard'))

        self.client.logout()
        response = self.client.post(
            reverse('accounts:login') + '?next=/accounts/profile/',
            {'email': self.coord_approved.email, 'password': 'TestPassword123!'},
        )
        self.assertRedirects(response, '/accounts/profile/')

    def test_logout_requires_post(self):
        self.client.force_login(self.coord_approved)

        response = self.client.get(reverse('accounts:logout'))
        self.assertEqual(response.status_code, 405)
        self.assertIn('_auth_user_id', self.client.session)

        response = self.client.post(reverse('accounts:logout'))
        self.assertRedirects(response, reverse('catalog:home'))
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_login_is_throttled_after_five_failed_attempts_per_ip_and_identifier(self):
        url = reverse('accounts:login')
        credentials = {'email': 'unknown@imovexa.cm', 'password': 'IncorrectPass123!'}
        for _ in range(5):
            response = self.client.post(url, credentials, REMOTE_ADDR='198.51.100.91')
            self.assertEqual(response.status_code, 200)

        response = self.client.post(url, credentials, REMOTE_ADDR='198.51.100.91')
        self.assertEqual(response.status_code, 429)
        self.assertContains(response, 'Too many failed sign-in attempts', status_code=429)

    def test_login_ip_limit_applies_across_different_identifiers(self):
        url = reverse('accounts:login')
        for attempt in range(10):
            response = self.client.post(
                url,
                {
                    'email': f'unknown-{attempt}@imovexa.cm',
                    'password': 'IncorrectPass123!',
                },
                REMOTE_ADDR='198.51.100.92',
            )
            self.assertLess(response.status_code, 500)

        response = self.client.post(
            url,
            {'email': 'another-identifier@imovexa.cm', 'password': 'IncorrectPass123!'},
            REMOTE_ADDR='198.51.100.92',
        )
        self.assertEqual(response.status_code, 429)

    @patch('apps.accounts.views.get_client_ip', return_value=None)
    def test_unknown_login_ip_uses_conservative_shared_fallback(self, get_ip):
        url = reverse('accounts:login')
        for attempt in range(10):
            response = self.client.post(
                url,
                {
                    'email': f'unresolved-{attempt}@imovexa.cm',
                    'password': 'IncorrectPass123!',
                },
            )
            self.assertLess(response.status_code, 500)
        response = self.client.post(
            url,
            {'email': 'unrelated@imovexa.cm', 'password': 'IncorrectPass123!'},
        )
        self.assertEqual(response.status_code, 429)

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

    @patch('apps.accounts.management.commands.change_hod_credentials.getpass.getpass')
    def test_change_hod_credentials_prompts_for_password_and_validates_confirmation(self, mock_getpass):
        mock_getpass.side_effect = [
            'S3cure-Random-HOD-Password!927',
            'S3cure-Random-HOD-Password!927',
        ]
        call_command(
            'change_hod_credentials',
            email='rotated.hod@imovexa.cm',
        )
        self.hod.refresh_from_db()
        self.assertEqual(self.hod.email, 'rotated.hod@imovexa.cm')
        self.assertTrue(self.hod.check_password('S3cure-Random-HOD-Password!927'))

    @patch('apps.accounts.management.commands.change_hod_credentials.getpass.getpass')
    def test_change_hod_credentials_rejects_password_mismatch(self, mock_getpass):
        mock_getpass.side_effect = ['S3cure-Random-HOD-Password!927', 'different-password']
        with self.assertRaises(CommandError):
            call_command(
                'change_hod_credentials',
                email='rotated.hod@imovexa.cm',
            )

    def test_change_hod_credentials_does_not_accept_password_argument(self):
        with self.assertRaises(TypeError):
            call_command(
                'change_hod_credentials',
                email='rotated.hod@imovexa.cm',
                password='secret-in-command-history',
            )

    def test_hod_cannot_change_another_hod_account(self):
        other_hod = CustomUser.objects.create_superuser(
            email='other.hod@imovexa.cm',
            password='TestPassword123!',
            full_name='Other HOD',
        )
        self.client.force_login(self.hod)
        url = reverse('accounts:hod_account_detail', kwargs={'user_id': other_hod.id})

        detail = self.client.get(url)
        self.assertEqual(detail.status_code, 200)
        self.assertFalse(detail.context['can_manage_account'])
        self.assertNotContains(detail, 'HOD Action Decision')

        response = self.client.post(url, {'action': 'suspend', 'reason': 'test'})
        self.assertEqual(response.status_code, 403)
        other_hod.refresh_from_db()
        self.assertEqual(other_hod.status, CustomUser.Status.ACTIVE)

    def test_hod_cannot_approve_a_staff_account(self):
        staff_agent = CustomUser.objects.create_user(
            email='agent.staff@imovexa.cm',
            password='TestPassword123!',
            full_name='Agent Support',
            role=CustomUser.Role.STAFF,
            status=CustomUser.Status.ACTIVE,
            is_approved=True,
        )
        self.client.force_login(self.hod)
        response = self.client.post(
            reverse('accounts:hod_account_detail', kwargs={'user_id': staff_agent.id}),
            {'action': 'approve'},
        )
        self.assertEqual(response.status_code, 403)
        staff_agent.refresh_from_db()
        self.assertEqual(staff_agent.status, CustomUser.Status.ACTIVE)

    def test_support_staff_suspension_and_reactivation_workflow(self):
        staff = CustomUser.objects.create_user(
            email='support.reactivation@imovexa.cm',
            password='TestPassword123!',
            full_name='Support Reactivation',
            role=CustomUser.Role.STAFF,
            status=CustomUser.Status.ACTIVE,
            is_active=True,
        )
        self.client.force_login(self.hod)
        url = reverse('accounts:hod_account_detail', kwargs={'user_id': staff.id})

        detail = self.client.get(url)
        self.assertIn(
            ('suspend', 'Suspend Account'),
            list(detail.context['action_form'].fields['action'].choices),
        )
        suspend_response = self.client.post(url, {'action': 'suspend', 'reason': 'Temporary suspension'})
        self.assertRedirects(
            suspend_response,
            reverse('accounts:hod_coordinator_detail', kwargs={'user_id': staff.id}),
        )
        staff.refresh_from_db()
        self.assertFalse(staff.is_active)
        self.assertEqual(staff.status, CustomUser.Status.SUSPENDED)

        detail = self.client.get(url)
        self.assertIn(
            ('reactivate', 'Reactivate Account'),
            list(detail.context['action_form'].fields['action'].choices),
        )
        reactivate_response = self.client.post(url, {'action': 'reactivate'})
        self.assertRedirects(
            reactivate_response,
            reverse('accounts:hod_coordinator_detail', kwargs={'user_id': staff.id}),
        )
        staff.refresh_from_db()
        self.assertTrue(staff.is_active)
        self.assertEqual(staff.status, CustomUser.Status.ACTIVE)

        staff.suspend(self.hod)
        staff.refresh_from_db()
        self.client.logout()
        suspended_login = self.client.post(reverse('accounts:login'), {
            'email': staff.email,
            'password': 'TestPassword123!',
        })
        self.assertNotIn('_auth_user_id', suspended_login.wsgi_request.session)

        staff.reactivate(hod_user=self.hod)
        reactivated_login = self.client.post(reverse('accounts:login'), {
            'email': staff.email,
            'password': 'TestPassword123!',
        })
        self.assertIn('_auth_user_id', reactivated_login.wsgi_request.session)

        choices = list(CoordinatorApprovalActionForm(target=staff).fields['action'].choices)
        self.assertNotIn(('approve', 'Approve Account'), choices)
        self.assertNotIn(('reject', 'Reject Application'), choices)

    def test_only_approved_suspended_coordinators_can_be_reactivated(self):
        self.coord_approved.suspend(self.hod, reason='Temporary review')
        self.coord_approved.refresh_from_db()
        self.assertFalse(self.coord_approved.is_active)
        self.client.force_login(self.hod)
        url = reverse('accounts:hod_account_detail', kwargs={'user_id': self.coord_approved.id})
        detail = self.client.get(url)
        self.assertIn(
            ('reactivate', 'Reactivate Account'),
            list(detail.context['action_form'].fields['action'].choices),
        )

        response = self.client.post(url, {'action': 'reactivate'})
        self.assertRedirects(
            response,
            reverse('accounts:hod_coordinator_detail', kwargs={'user_id': self.coord_approved.id}),
        )
        self.coord_approved.refresh_from_db()
        self.assertEqual(self.coord_approved.status, CustomUser.Status.ACTIVE)
        self.assertTrue(self.coord_approved.is_active)
        self.assertTrue(self.coord_approved.is_approved)

        self.coord_pending.reject(self.hod, reason='Not approved')
        with self.assertRaises(ValidationError):
            self.coord_pending.reactivate(hod_user=self.hod)
        self.coord_pending.refresh_from_db()
        self.assertEqual(self.coord_pending.status, CustomUser.Status.REJECTED)
        self.assertFalse(self.coord_pending.is_approved)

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

    @override_settings(TRUSTED_PROXY_IPS=['10.0.0.0/8'])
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
        self.client.post(
            reverse('accounts:register'),
            reg_payload,
            REMOTE_ADDR='10.1.2.3',
            HTTP_X_FORWARDED_FOR='198.51.100.42',
        )
        first = CustomUser.objects.get(email='repeat1@imovexa.cm')
        first.delete()

        reg_payload['email'] = 'repeat2@imovexa.cm'
        self.client.post(
            reverse('accounts:register'),
            reg_payload,
            REMOTE_ADDR='10.1.2.3',
            HTTP_X_FORWARDED_FOR='198.51.100.42',
        )
        second = CustomUser.objects.get(email='repeat2@imovexa.cm')

        self.assertEqual(RegistrationFingerprint.objects.filter(ip_hash=second.registration_ip_hash).count(), 2)
        self.assertTrue(
            ActivityLog.objects.filter(
                action='DUPLICATE_IP_REGISTRATION',
                ip_address='198.51.100.42',
            ).exists()
        )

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
