from django.conf import settings
from django.test import Client, TestCase
from django.urls import reverse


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
