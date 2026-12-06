"""Settings that matter when the app runs behind a reverse proxy with gunicorn."""
import importlib
import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from .api import client_address
from .test_api import StudentApiFixture


class ClientAddressTest(SimpleTestCase):
    def request(self, **meta):
        return RequestFactory().get('/api/v1/config', REMOTE_ADDR='10.0.0.5', **meta)

    @override_settings(CAMPUS_BEHIND_PROXY=False)
    def test_forwarded_header_is_ignored_without_a_trusted_proxy(self):
        self.assertEqual(client_address(self.request(HTTP_X_FORWARDED_FOR='203.0.113.9')), '10.0.0.5')

    @override_settings(CAMPUS_BEHIND_PROXY=True)
    def test_only_the_entry_added_by_our_proxy_is_used(self):
        self.assertEqual(client_address(self.request(HTTP_X_FORWARDED_FOR='1.2.3.4, 198.51.100.7')), '198.51.100.7')  # first entry is client-supplied
        self.assertEqual(client_address(self.request(HTTP_X_FORWARDED_FOR='198.51.100.7')), '198.51.100.7')
        self.assertEqual(client_address(self.request()), '10.0.0.5')
        self.assertEqual(len(client_address(self.request(HTTP_X_FORWARDED_FOR='x' * 500))), 64)


class ProxyRequestTest(StudentApiFixture, TestCase):
    def write(self, **headers):
        return self.client.post('/api/v1/auth/email-code', data='{"email":"proxy@example.test"}', content_type='application/json',
                                HTTP_X_CSRFTOKEN=self.django_csrf, **headers)

    @override_settings(CAMPUS_BEHIND_PROXY=True, SECURE_PROXY_SSL_HEADER=('HTTP_X_FORWARDED_PROTO', 'https'))
    def test_https_origin_is_accepted_when_the_proxy_says_the_request_was_https(self):
        # The proxy passes the public Host header through, as nginx does with `proxy_set_header Host $host`.
        proxied = {'HTTP_HOST': 'testserver', 'HTTP_X_FORWARDED_PROTO': 'https'}
        self.assertEqual(self.write(HTTP_ORIGIN='https://testserver', **proxied).status_code, 200)
        self.assertEqual(self.write(HTTP_ORIGIN='https://evil.example', **proxied).status_code, 403)
        self.assertEqual(self.write(HTTP_ORIGIN='http://testserver', **proxied).status_code, 403)  # plain-HTTP origin on an HTTPS site

    def test_forwarded_proto_cannot_be_faked_without_the_proxy_setting(self):
        self.assertEqual(self.write(HTTP_ORIGIN='https://testserver', HTTP_HOST='testserver', HTTP_X_FORWARDED_PROTO='https').status_code, 403)

    @override_settings(CAMPUS_BEHIND_PROXY=True)
    def test_rate_limit_follows_the_real_client_not_the_proxy(self):
        seen = []
        original = self.app.dispatch
        with patch.object(self.app, 'dispatch', side_effect=lambda *a, **k: seen.append(a[-1]) or original(*a, **k)):
            self.write(HTTP_ORIGIN='http://testserver', HTTP_X_FORWARDED_FOR='spoofed, 198.51.100.7')
        self.assertEqual(seen, ['198.51.100.7'])


class ProductionConfigTest(SimpleTestCase):
    def test_wsgi_entry_point_exists_for_gunicorn(self):
        module = importlib.import_module('campus_backend.wsgi')
        self.assertTrue(callable(module.application))

    def test_proxy_setting_comes_only_from_the_environment(self):
        root = Path(__file__).resolve().parents[1]
        code = 'from django.conf import settings; print(settings.CAMPUS_BEHIND_PROXY, getattr(settings, "SECURE_PROXY_SSL_HEADER", None))'
        def run(**extra):
            env = {k: v for k, v in os.environ.items() if k != 'DJANGO_BEHIND_PROXY'}
            env.update(DJANGO_SETTINGS_MODULE='campus_backend.settings', **extra)
            return subprocess.run([sys.executable, '-c', code], cwd=root, env=env, capture_output=True, text=True).stdout.strip()
        self.assertEqual(run(), 'False None')
        self.assertEqual(run(DJANGO_BEHIND_PROXY='1'), "True ('HTTP_X_FORWARDED_PROTO', 'https')")
        self.assertEqual(run(DJANGO_BEHIND_PROXY='true'), 'False None')

    def settings_in_subprocess(self, code, **extra):
        root = Path(__file__).resolve().parents[1]
        env = {k: v for k, v in os.environ.items() if not k.startswith('DJANGO_')}
        env.update(DJANGO_SETTINGS_MODULE='campus_backend.settings', **extra)
        result = subprocess.run([sys.executable, '-c', 'from django.conf import settings; ' + code],
                                cwd=root, env=env, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip()

    def test_runtime_data_can_live_outside_the_release(self):
        # On the server each release is a new folder, so photos and static files must not live inside it.
        code = 'print(settings.RUNTIME_DIR, settings.CAMPUS_RUNTIME_DIR, settings.STATIC_ROOT, sep="|")'
        shared = '/srv/samewave/shared/runtime'
        self.assertEqual(self.settings_in_subprocess(code, DJANGO_RUNTIME_DIR=shared, DJANGO_SECRET_KEY='s' * 60,
                                                     DJANGO_DATABASE_URL='postgresql://u:p@127.0.0.1:5432/samewave'),
                         '|'.join([shared, shared + '/django-campus', shared + '/django-static']))
        default = self.settings_in_subprocess('print(settings.RUNTIME_DIR)')
        self.assertTrue(default.endswith('/.runtime'), default)

    def test_production_trusts_only_https_origins_of_allowed_hosts(self):
        code = 'print(settings.CSRF_TRUSTED_ORIGINS, settings.SESSION_COOKIE_SECURE, settings.DEBUG)'
        out = self.settings_in_subprocess(
            code, DJANGO_ENV='production', DJANGO_SECRET_KEY='s' * 60,
            DJANGO_ALLOWED_HOSTS='campus-vm.example.net',
            DJANGO_DATABASE_URL='postgresql://u:p@127.0.0.1:5432/samewave')
        self.assertEqual(out, "['https://campus-vm.example.net'] True False")

    def test_the_site_domain_and_the_azure_name_are_both_trusted_over_https(self):
        # Server setting since 2026-11-30: the site address first.
        out = self.settings_in_subprocess(
            'print(settings.ALLOWED_HOSTS, settings.CSRF_TRUSTED_ORIGINS)', DJANGO_ENV='production', DJANGO_SECRET_KEY='s' * 60,
            DJANGO_ALLOWED_HOSTS='campus.example.org,campus-vm.example.net',
            DJANGO_DATABASE_URL='postgresql://u:p@127.0.0.1:5432/samewave')
        self.assertEqual(out, "['campus.example.org', 'campus-vm.example.net'] "
                              "['https://campus.example.org', 'https://campus-vm.example.net']")
