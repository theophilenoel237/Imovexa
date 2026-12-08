import os
import subprocess
import sys
from django.conf import settings
from django.test import Client, RequestFactory, SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.core import mail
from apps.core.models import ActivityLog, SupportRequest
from apps.core.network import get_client_ip
from django.core.cache import cache
from unittest.mock import patch


class LanguageSwitcherTests(TestCase):
    def setUp(self):
        self.client = Client()

    def test_language_switch_post_reloads_target_in_french_and_back_to_english(self):
        """Switching language via POST redirects to the same path with query params and renders French."""
        target = f"{reverse('catalog:search')}?type=RENT"
        resp_fr = self.client.post(
            reverse('core:set_language', kwargs={'lang_code': 'fr'}),
            {'next': target},
            follow=True,
        )
        self.assertEqual(resp_fr.redirect_chain, [(target, 302)])
        self.assertEqual(resp_fr.status_code, 200)
        self.assertEqual(self.client.cookies[settings.LANGUAGE_COOKIE_NAME].value, 'fr')
        self.assertContains(resp_fr, 'Accueil')

        resp_en = self.client.post(
            reverse('core:set_language', kwargs={'lang_code': 'en'}),
            {'next': target},
            follow=True,
        )
        self.assertEqual(resp_en.redirect_chain, [(target, 302)])
        self.assertEqual(resp_en.status_code, 200)
        self.assertEqual(self.client.cookies[settings.LANGUAGE_COOKIE_NAME].value, 'en')
        self.assertContains(resp_en, 'Home')

    def test_language_switch_rejects_external_or_loop_next_url(self):
        """External or self-loop next URLs fall back safely to '/'."""
        resp = self.client.post(
            reverse('core:set_language', kwargs={'lang_code': 'fr'}),
            {'next': 'https://evil.example.com/phish'},
        )
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(resp['Location'], '/')
        self.assertIn('no-store', resp['Cache-Control'])


class ProductionSettingsTests(SimpleTestCase):
    def _settings_process(self, probe=None, **environment):
        child_environment = os.environ.copy()
        for key in (
            'DJANGO_DEBUG',
            'DJANGO_SECRET_KEY',
            'DJANGO_ALLOWED_HOSTS',
            'DJANGO_CSRF_TRUSTED_ORIGINS',
            'DJANGO_TRUSTED_PROXY_IPS',
            'RENDER_EXTERNAL_HOSTNAME',
            'DATABASE_URL',
            'DB_ENGINE',
            'DB_NAME',
            'DB_USER',
            'DB_PASSWORD',
            'DB_HOST',
            'DB_PORT',
        ):
            child_environment.pop(key, None)
        child_environment['DJANGO_DEBUG'] = 'False'
        child_environment.update(environment)
        return subprocess.run(
            [
                sys.executable,
                '-c',
                probe or (
                    'from imovexa_project import settings; '
                    'print(settings.DEBUG, settings.SECURE_SSL_REDIRECT, '
                    'settings.SESSION_COOKIE_SECURE, settings.CSRF_COOKIE_SECURE)'
                ),
            ],
            cwd=settings.BASE_DIR,
            env=child_environment,
            capture_output=True,
            text=True,
            check=False,
        )

    def test_missing_production_secret_fails_closed_by_default(self):
        result = self._settings_process()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Set DJANGO_SECRET_KEY', result.stderr)

    def test_production_settings_default_to_secure_values(self):
        result = self._settings_process(
            DJANGO_SECRET_KEY='S3cure-Long-Random-Production-Key-8vQ!mT2nX7pL4wC9eR6zH0',
            DJANGO_ALLOWED_HOSTS='market.example.com',
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), 'False True True True')

    def test_render_hostname_is_added_to_allowed_hosts_and_csrf_origins(self):
        result = self._settings_process(
            "from imovexa_project import settings; "
            "print(settings.ALLOWED_HOSTS, settings.CSRF_TRUSTED_ORIGINS, "
            "settings.SECURE_PROXY_SSL_HEADER)",
            DJANGO_SECRET_KEY='R7x!vK9mP2qL5nT8wY3cH6sD4fG1jB0eUaZ%&Q2nM8vP5kL9hX',
            RENDER_EXTERNAL_HOSTNAME='imovexa.onrender.com',
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('imovexa.onrender.com', result.stdout)
        self.assertIn('https://imovexa.onrender.com', result.stdout)
        self.assertIn("('HTTP_X_FORWARDED_PROTO', 'https')", result.stdout)

    def test_staticfiles_storage_keeps_local_development_independent_of_collectstatic(self):
        result = self._settings_process(
            "from imovexa_project import settings; "
            "print(settings.STORAGES['staticfiles']['BACKEND'])",
            DJANGO_DEBUG='True',
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            result.stdout.strip(),
            'django.contrib.staticfiles.storage.StaticFilesStorage',
        )

    def test_production_staticfiles_use_whitenoise_manifest_storage(self):
        result = self._settings_process(
            "from imovexa_project import settings; "
            "print(settings.STORAGES['staticfiles']['BACKEND'])",
            DJANGO_SECRET_KEY='R7x!vK9mP2qL5nT8wY3cH6sD4fG1jB0eUaZ%&Q2nM8vP5kL9hX',
            DJANGO_ALLOWED_HOSTS='market.example.com',
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            result.stdout.strip(),
            'whitenoise.storage.CompressedManifestStaticFilesStorage',
        )

    def test_weak_placeholder_production_secret_fails_closed(self):
        for secret in (
            'change-in-production-with-a-secure-random-key',
            'A' * 50,
            '1234567890' * 5,
        ):
            with self.subTest(secret=secret[:20]):
                result = self._settings_process(
                    DJANGO_SECRET_KEY=secret,
                    DJANGO_ALLOWED_HOSTS='market.example.com',
                )
                self.assertNotEqual(result.returncode, 0)

    def test_legitimate_generated_secret_key_is_accepted(self):
        result = self._settings_process(
            DJANGO_SECRET_KEY='R7x!vK9mP2qL5nT8wY3cH6sD4fG1jB0eUaZ%&Q2nM8vP5kL9hX',
            DJANGO_ALLOWED_HOSTS='market.example.com',
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_invalid_trusted_proxy_configuration_fails_closed(self):
        result = self._settings_process(
            DJANGO_SECRET_KEY='R7x!vK9mP2qL5nT8wY3cH6sD4fG1jB0eUaZ%&Q2nM8vP5kL9hX',
            DJANGO_ALLOWED_HOSTS='market.example.com',
            DJANGO_TRUSTED_PROXY_IPS='10.0.0.0/999,not-a-network',
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('DJANGO_TRUSTED_PROXY_IPS', result.stderr)

    def test_sqlite_remains_the_default_database(self):
        result = self._settings_process(
            "from imovexa_project import settings; "
            "print(settings.DATABASES['default']['ENGINE'])",
            DJANGO_DEBUG='True',
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), 'django.db.backends.sqlite3')

    def test_mysql_and_mariadb_use_the_installed_mysqlclient_driver(self):
        for engine in ('mysql', 'mariadb'):
            with self.subTest(engine=engine):
                result = self._settings_process(
                    "from imovexa_project import settings; import MySQLdb; "
                    "print(settings.DATABASES['default']['ENGINE'])",
                    DJANGO_DEBUG='True',
                    DB_ENGINE=engine,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout.strip(), 'django.db.backends.mysql')

    def test_database_url_configures_postgresql_and_takes_precedence(self):
        result = self._settings_process(
            "from imovexa_project import settings; "
            "db = settings.DATABASES['default']; "
            "print(db['ENGINE'], db['NAME'], db['CONN_MAX_AGE'])",
            DJANGO_DEBUG='True',
            DATABASE_URL='postgresql://localhost:5432/imovexa',
            DB_ENGINE='mysql',
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            result.stdout.strip(),
            'django.db.backends.postgresql imovexa 600',
        )

    def test_unknown_database_engine_is_rejected(self):
        result = self._settings_process(
            "from imovexa_project import settings",
            DJANGO_DEBUG='True',
            DB_ENGINE='postgres',
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('DB_ENGINE must be', result.stderr)


class TrustedClientIpTests(SimpleTestCase):
    def setUp(self):
        self.request_factory = RequestFactory()

    @override_settings(TRUSTED_PROXY_IPS=[])
    def test_untrusted_forwarded_header_is_ignored(self):
        request = self.request_factory.get(
            '/',
            HTTP_X_FORWARDED_FOR='203.0.113.25',
            REMOTE_ADDR='198.51.100.10',
        )
        self.assertEqual(get_client_ip(request), '198.51.100.10')

    @override_settings(TRUSTED_PROXY_IPS=['10.0.0.0/8'])
    def test_forwarded_chain_is_walked_through_trusted_proxies(self):
        request = self.request_factory.get(
            '/',
            HTTP_X_FORWARDED_FOR='203.0.113.25, 10.1.2.3',
            REMOTE_ADDR='10.1.2.4',
        )
        self.assertEqual(get_client_ip(request), '203.0.113.25')

    @override_settings(TRUSTED_PROXY_IPS=['10.0.0.0/8'])
    def test_malformed_forwarded_header_falls_back_to_peer(self):
        request = self.request_factory.get(
            '/',
            HTTP_X_FORWARDED_FOR='not-an-ip',
            REMOTE_ADDR='10.1.2.4',
        )
        self.assertEqual(get_client_ip(request), '10.1.2.4')


class ActivityLogClientIpTests(TestCase):
    def test_log_uses_trusted_client_ip_resolution(self):
        request = RequestFactory().get(
            '/',
            HTTP_X_FORWARDED_FOR='203.0.113.25',
            REMOTE_ADDR='198.51.100.10',
        )
        log = ActivityLog.log(actor=None, action='TEST_IP', request=request)
        self.assertEqual(log.ip_address, '198.51.100.10')


@override_settings(
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
    IMOVEXA_SUPPORT_EMAIL='support@example.com',
)
class ContactFormTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_valid_contact_form_sends_support_email_and_redirects(self):
        response = self.client.post(
            reverse('core:contact'),
            {
                'name': 'Marie Dupont',
                'email': 'marie@example.com',
                'phone': '',
                'subject': 'Property question',
                'message': 'Please contact me about your services.',
                'website': '',
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Your message has been sent to our support team.')
        self.assertEqual(len(mail.outbox), 2)
        self.assertEqual(mail.outbox[0].to, ['support@example.com'])
        self.assertEqual(mail.outbox[0].reply_to, ['marie@example.com'])
        self.assertIn('Please contact me about your services.', mail.outbox[0].body)
        self.assertEqual(mail.outbox[1].to, ['marie@example.com'])
        self.assertEqual(mail.outbox[1].reply_to, ['support@example.com'])
        self.assertIn('We received your message', mail.outbox[1].body)
        support_request = SupportRequest.objects.get(email='marie@example.com')
        self.assertEqual(support_request.status, SupportRequest.Status.NEW)
        self.assertTrue(support_request.customer_acknowledgement_sent)
        self.assertFalse(support_request.support_delivery_failed)

    def test_contact_form_requires_a_reply_channel_and_rejects_spam_honeypot(self):
        base_data = {
            'name': 'Automated sender',
            'email': '',
            'phone': '',
            'subject': 'Question',
            'message': 'Please contact me about your services.',
        }
        no_contact = self.client.post(reverse('core:contact'), base_data)
        self.assertEqual(no_contact.status_code, 200)
        self.assertContains(no_contact, 'Provide an email address or phone number')

        base_data.update({'phone': '+237 670 00 00 00', 'website': 'spam.example'})
        spam = self.client.post(reverse('core:contact'), base_data)
        self.assertEqual(spam.status_code, 200)
        self.assertContains(spam, 'This message could not be accepted.')
        self.assertEqual(mail.outbox, [])

    @patch('apps.core.views.deliver_notification_email', return_value=False)
    def test_delivery_failure_is_visible_and_preserves_form_values(self, deliver_email):
        response = self.client.post(
            reverse('core:contact'),
            {
                'name': 'Jean Paul',
                'email': '',
                'phone': '+237 670 00 00 00',
                'subject': 'Support request',
                'message': 'I need help with my account.',
                'website': '',
            },
        )

        self.assertEqual(response.status_code, 503)
        self.assertContains(response, 'We could not deliver your message right now', status_code=503)
        self.assertEqual(response.context['form']['name'].value(), 'Jean Paul')
        deliver_email.assert_called_once()
        support_request = SupportRequest.objects.get(email='')
        self.assertTrue(support_request.support_delivery_failed)
