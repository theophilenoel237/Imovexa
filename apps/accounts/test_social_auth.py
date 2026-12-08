from types import SimpleNamespace

from allauth.account.models import EmailAddress
from allauth.core.exceptions import ImmediateHttpResponse
from allauth.core.context import request_context
from allauth.socialaccount.models import SocialAccount, SocialApp, SocialLogin
from allauth.socialaccount.providers.google.provider import GoogleProvider
from django.contrib.auth.models import AnonymousUser
from django.contrib.messages.storage.fallback import FallbackStorage
from django.test import Client, RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils.translation import override as override_language

from apps.accounts.adapters import ImovexaSocialAccountAdapter
from apps.accounts.models import CustomUser, RegistrationFingerprint
from apps.core.models import ActivityLog
from allauth.socialaccount.internal.flows.login import complete_login


GOOGLE_SETTINGS = {
    'google': {
        'SCOPE': ['profile', 'email'],
        'APPS': [{
            'client_id': 'test-client-id',
            'secret': 'test-client-secret',
            'key': '',
        }],
    },
}


class GoogleSignInTests(TestCase):
    def setUp(self):
        self.client = Client()

    def test_google_buttons_remain_visible_when_credentials_are_unconfigured(self):
        with override_settings(GOOGLE_OAUTH_ENABLED=False):
            login_response = self.client.get(reverse('accounts:login'))
            register_response = self.client.get(reverse('accounts:register'))

        self.assertContains(login_response, 'Continue with Google')
        self.assertContains(register_response, 'Continue with Google')
        self.assertContains(
            login_response,
            reverse('accounts:google_not_configured'),
        )
        self.assertContains(
            register_response,
            reverse('accounts:google_not_configured'),
        )
        self.assertLess(
            register_response.content.index(b'google-signin-button'),
            register_response.content.index(b'Create Coordinator Account'),
        )
        self.assertContains(
            register_response,
            'form="coordinator-registration-form"',
        )

    def test_unconfigured_google_button_shows_a_clear_message(self):
        response = self.client.post(
            reverse('accounts:google_not_configured'),
            {'source': 'register'},
            follow=True,
        )

        self.assertEqual(response.redirect_chain, [(reverse('accounts:register'), 302)])
        self.assertContains(
            response,
            'Google sign-in is not configured on this server yet.',
        )

    @override_settings(
        GOOGLE_OAUTH_ENABLED=True,
        SOCIALACCOUNT_PROVIDERS=GOOGLE_SETTINGS,
    )
    def test_google_buttons_use_french_translations(self):
        with override_language('fr'):
            login_response = self.client.get(
                reverse('accounts:login'),
                HTTP_ACCEPT_LANGUAGE='fr',
            )
            register_response = self.client.get(
                reverse('accounts:register'),
                HTTP_ACCEPT_LANGUAGE='fr',
            )

        self.assertContains(login_response, 'Continuer avec Google')
        self.assertContains(register_response, 'Continuer avec Google')
        self.assertContains(login_response, 'OU')

    @override_settings(
        GOOGLE_OAUTH_ENABLED=True,
        SOCIALACCOUNT_PROVIDERS=GOOGLE_SETTINGS,
    )
    def test_google_buttons_are_available_on_login_and_registration(self):
        login_response = self.client.get(reverse('accounts:login'))
        register_response = self.client.get(reverse('accounts:register'))

        self.assertContains(login_response, 'Continue with Google')
        self.assertContains(register_response, 'Continue with Google')
        self.assertContains(login_response, reverse('google_login'))
        self.assertContains(register_response, reverse('google_login'))
        self.assertContains(login_response, 'img/google-g.svg')
        self.assertContains(register_response, 'img/google-g.svg')

    @override_settings(
        GOOGLE_OAUTH_ENABLED=True,
        SOCIALACCOUNT_PROVIDERS=GOOGLE_SETTINGS,
    )
    def test_google_login_route_starts_oauth_redirect(self):
        client = Client(enforce_csrf_checks=True)
        login_page = client.get(reverse('accounts:login'))
        csrf_token = login_page.cookies['csrftoken'].value
        response = client.post(
            reverse('google_login'),
            HTTP_X_CSRFTOKEN=csrf_token,
        )

        self.assertEqual(response.status_code, 302)
        self.assertIn('accounts.google.com', response['Location'])

    def test_allauth_password_login_route_is_not_exposed(self):
        response = self.client.get('/auth/login/')

        self.assertRedirects(response, reverse('accounts:login'))

    def test_cancelled_and_invalid_google_callbacks_show_safe_error_pages(self):
        cancelled_response = self.client.get(reverse('socialaccount_login_cancelled'))
        invalid_response = self.client.get(reverse('socialaccount_login_error'))

        self.assertEqual(cancelled_response.status_code, 200)
        self.assertEqual(invalid_response.status_code, 401)

    @override_settings(
        GOOGLE_OAUTH_ENABLED=True,
        SOCIALACCOUNT_PROVIDERS=GOOGLE_SETTINGS,
    )
    def test_google_callback_rejects_missing_or_invalid_oauth_state(self):
        response = self.client.get(
            reverse('google_callback'),
            {'code': 'fake-code', 'state': 'invalid-state'},
        )

        self.assertEqual(response.status_code, 401)
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_google_signup_creates_an_active_coordinator_and_audit_records(self):
        request = RequestFactory().post(
            '/auth/google/login/callback/',
            REMOTE_ADDR='198.51.100.40',
        )
        request.user = AnonymousUser()
        request.session = {}
        sociallogin = SocialLogin(
            account=SocialAccount(
                provider='google',
                uid='google-user-001',
                extra_data={},
            ),
            user=CustomUser(),
            email_addresses=[
                EmailAddress(
                    email='coordinator@example.com',
                    verified=True,
                    primary=True,
                ),
            ],
        )
        adapter = ImovexaSocialAccountAdapter()
        adapter.populate_user(
            request,
            sociallogin,
            {
                'email': 'Coordinator@Example.com',
                'first_name': 'Google',
                'last_name': 'Coordinator',
            },
        )

        user = adapter.save_user(request, sociallogin)

        self.assertEqual(user.email, 'coordinator@example.com')
        self.assertEqual(user.full_name, 'Google Coordinator')
        self.assertEqual(user.role, CustomUser.Role.COORDINATOR)
        self.assertEqual(user.status, CustomUser.Status.ACTIVE)
        self.assertTrue(user.is_approved)
        self.assertTrue(user.is_active)
        self.assertFalse(user.has_usable_password())
        self.assertTrue(user.trial_started_at)
        self.assertTrue(user.registration_ip_hash)
        self.assertTrue(
            EmailAddress.objects.filter(
                user=user,
                email=user.email,
                verified=True,
            ).exists()
        )
        self.assertTrue(
            RegistrationFingerprint.objects.filter(user=user).exists()
        )
        self.assertTrue(
            ActivityLog.objects.filter(
                actor=user,
                action='COORDINATOR_REGISTERED',
            ).exists()
        )

    def test_google_login_rejects_pending_existing_coordinator(self):
        user = CustomUser.objects.create_user(
            email='pending@example.com',
            password='TestPassword123!',
            full_name='Pending Coordinator',
            role=CustomUser.Role.COORDINATOR,
            status=CustomUser.Status.PENDING_APPROVAL,
            is_approved=False,
        )
        request = RequestFactory().get('/auth/google/login/callback/')
        request.user = AnonymousUser()
        request.session = {}
        request._messages = FallbackStorage(request)
        sociallogin = SocialLogin(
            account=SocialAccount(provider='google', uid='existing-pending'),
            user=user,
        )

        with self.assertRaises(ImmediateHttpResponse) as context:
            ImovexaSocialAccountAdapter().pre_social_login(request, sociallogin)

        self.assertEqual(
            context.exception.response['Location'],
            reverse('accounts:approval_pending'),
        )

    def test_google_login_rejects_inactive_existing_account(self):
        user = CustomUser.objects.create_user(
            email='inactive@example.com',
            password='TestPassword123!',
            full_name='Inactive Coordinator',
            role=CustomUser.Role.COORDINATOR,
            status=CustomUser.Status.SUSPENDED,
            is_approved=True,
            is_active=False,
        )
        request = RequestFactory().get('/auth/google/login/callback/')
        request.user = AnonymousUser()
        request.session = {}
        request._messages = FallbackStorage(request)
        sociallogin = SocialLogin(
            account=SocialAccount(provider='google', uid='existing-inactive'),
            user=user,
        )

        with self.assertRaises(ImmediateHttpResponse) as context:
            ImovexaSocialAccountAdapter().pre_social_login(request, sociallogin)

        self.assertEqual(
            context.exception.response['Location'],
            reverse('accounts:account_inactive'),
        )

    def test_unverified_google_email_cannot_create_or_link_an_account(self):
        existing_user = CustomUser.objects.create_user(
            email='existing@example.com',
            password='TestPassword123!',
            full_name='Existing Coordinator',
            role=CustomUser.Role.COORDINATOR,
            status=CustomUser.Status.ACTIVE,
            is_approved=True,
        )
        request = self._request()
        sociallogin = SocialLogin(
            account=SocialAccount(provider='google', uid='unverified-google'),
            user=CustomUser(email=existing_user.email),
            email_addresses=[
                EmailAddress(email=existing_user.email, verified=False),
            ],
        )

        with self.assertRaises(ImmediateHttpResponse) as context:
            ImovexaSocialAccountAdapter().pre_social_login(request, sociallogin)

        self.assertEqual(
            context.exception.response['Location'],
            reverse('accounts:login'),
        )
        self.assertEqual(CustomUser.objects.filter(email__iexact=existing_user.email).count(), 1)
        self.assertFalse(SocialAccount.objects.filter(uid='unverified-google').exists())

    def test_google_provider_uses_verified_email_claim_from_google(self):
        request = self._request()
        app = SocialApp(
            provider='google',
            name='Google',
            client_id='test-client-id',
            secret='test-client-secret',
        )
        provider = GoogleProvider(request, app=app)

        verified = provider.extract_email_addresses({
            'email': 'verified@example.com',
            'email_verified': True,
        })
        unverified = provider.extract_email_addresses({
            'email': 'unverified@example.com',
            'email_verified': False,
        })

        self.assertTrue(verified[0].verified)
        self.assertFalse(unverified[0].verified)

    @override_settings(
        SOCIALACCOUNT_PROVIDERS={
            'google': {
                'SCOPE': ['profile', 'email'],
                'EMAIL_AUTHENTICATION': True,
                'APPS': GOOGLE_SETTINGS['google']['APPS'],
            },
        },
    )
    def test_verified_google_email_links_existing_account_without_losing_password(self):
        user = CustomUser.objects.create_user(
            email='existing@example.com',
            password='TestPassword123!',
            full_name='Existing Coordinator',
            role=CustomUser.Role.COORDINATOR,
            status=CustomUser.Status.ACTIVE,
            is_approved=True,
        )
        request = self._request()
        app = SocialApp(
            provider='google',
            name='Google',
            client_id='test-client-id',
            secret='test-client-secret',
            settings={'email_authentication': True},
        )
        provider = GoogleProvider(request, app=app)
        sociallogin = SocialLogin(
            account=SocialAccount(
                provider='google',
                uid='verified-existing-google',
                extra_data={},
            ),
            user=CustomUser(),
            provider=provider,
            email_addresses=[
                EmailAddress(email=user.email, verified=True, primary=True),
            ],
        )

        with request_context(request):
            response = complete_login(request, sociallogin)

        user.refresh_from_db()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(request.session['_auth_user_id'], str(user.pk))
        self.assertTrue(user.check_password('TestPassword123!'))
        self.assertTrue(
            SocialAccount.objects.filter(
                user=user,
                provider='google',
                uid='verified-existing-google',
            ).exists()
        )
        self.assertTrue(
            EmailAddress.objects.filter(user=user, email=user.email, verified=True).exists()
        )

    def test_existing_google_link_logs_in_and_redirects_by_user_role(self):
        user = CustomUser.objects.create_user(
            email='linked@example.com',
            password=None,
            full_name='Linked Coordinator',
            role=CustomUser.Role.COORDINATOR,
            status=CustomUser.Status.ACTIVE,
            is_approved=True,
        )
        SocialAccount.objects.create(
            user=user,
            provider='google',
            uid='already-linked-google',
        )
        request = self._request()
        app = SocialApp(
            provider='google',
            name='Google',
            client_id='test-client-id',
            secret='test-client-secret',
        )
        sociallogin = SocialLogin(
            account=SocialAccount(
                provider='google',
                uid='already-linked-google',
                extra_data={},
            ),
            user=CustomUser(),
            provider=GoogleProvider(request, app=app),
        )

        with request_context(request):
            response = complete_login(request, sociallogin)

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], reverse('dashboard:home'))
        self.assertEqual(request.session['_auth_user_id'], str(user.pk))
        self.assertEqual(user.role, CustomUser.Role.COORDINATOR)
        self.assertTrue(
            ActivityLog.objects.filter(actor=user, action='USER_LOGIN').exists()
        )

    @override_settings(GOOGLE_OAUTH_ENABLED=False)
    def test_signup_is_closed_except_for_enabled_google_provider(self):
        adapter = ImovexaSocialAccountAdapter()
        google_login = SimpleNamespace(
            account=SimpleNamespace(provider='google'),
        )
        other_login = SimpleNamespace(
            account=SimpleNamespace(provider='facebook'),
        )

        with override_settings(GOOGLE_OAUTH_ENABLED=True):
            self.assertTrue(adapter.is_open_for_signup(None, google_login))
            self.assertFalse(adapter.is_open_for_signup(None, other_login))

        with override_settings(GOOGLE_OAUTH_ENABLED=False):
            self.assertFalse(adapter.is_open_for_signup(None, google_login))
        self.assertFalse(adapter.is_open_for_signup(None, other_login))

    def _request(self):
        request = RequestFactory().get('/auth/google/login/callback/')
        request.user = AnonymousUser()
        request.session = self.client.session
        request._messages = FallbackStorage(request)
        return request
