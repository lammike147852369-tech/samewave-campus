import os
import subprocess
import sys
from pathlib import Path
from unittest import TestCase as SimpleTestCase
from django.core.exceptions import ImproperlyConfigured
from django.contrib.auth import get_user_model
from django.contrib.staticfiles import finders
from django.conf import settings
from django.test import TestCase, override_settings
from django.urls import reverse
from campus_backend.configuration import database_from_url


class CampusViewsTest(TestCase):
    def test_home_explains_scaffold_scope(self):
        response = self.client.get(reverse('campus:backend'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'P0 业务服务已通过 Django 接入')
        self.assertContains(response, 'campus_backend')
        self.assertIn('no-store', response['Cache-Control'])

    def test_health_has_only_public_liveness_information(self):
        response = self.client.get(reverse('campus:health'))
        self.assertEqual(response.json(), {'status': 'ok', 'service': 'campus-django', 'scope': 'p0-integration'})
        self.assertEqual(response['X-Content-Type-Options'], 'nosniff')
        self.assertIn('no-store', response['Cache-Control'])

    def test_post_does_not_create_a_fake_business_action(self):
        self.assertEqual(self.client.post(reverse('campus:health')).status_code, 405)

    @override_settings(ALLOWED_HOSTS=['localhost'])
    def test_unknown_host_is_rejected(self):
        self.assertEqual(self.client.get('/', HTTP_HOST='evil.example').status_code, 400)

    def test_admin_requires_login(self):
        response = self.client.get('/admin/')
        self.assertEqual(response.status_code, 302)
        self.assertIn('/admin/login/', response['Location'])

    def test_csrf_is_enforced_on_admin_login(self):
        from django.test import Client
        response = Client(enforce_csrf_checks=True).post('/admin/login/', {'username': 'test', 'password': 'test'})
        self.assertEqual(response.status_code, 403)


class ConfigurationTest(SimpleTestCase):
    def test_postgres_url_decodes_credentials_and_ssl(self):
        config = database_from_url('postgresql://test:pass%40word@localhost:5433/campus?sslmode=require')
        self.assertEqual(config['PASSWORD'], 'pass@word')
        self.assertEqual(config['PORT'], 5433)
        self.assertEqual(config['OPTIONS'], {'sslmode': 'require'})

    def test_invalid_databases_are_rejected(self):
        for value in ('sqlite:///data.db', 'postgresql:///campus', 'postgresql://localhost', 'postgresql://localhost:invalid/db', 'postgresql://localhost/db?sslmode=wrong'):
            with self.assertRaises(ImproperlyConfigured):
                database_from_url(value)

    def test_production_cannot_fall_back_to_local_secret(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith('DJANGO_')}
        env['DJANGO_ENV'] = 'production'
        result = subprocess.run([sys.executable, 'manage.py', 'check'], cwd=Path(__file__).resolve().parents[1], env=env, capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Production requires DJANGO_SECRET_KEY', result.stderr)


class AdminInterfaceTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = get_user_model().objects.create_superuser(
            username='admin-test', email='admin@example.test', password='Test-only-8v$93k')
        cls.member = get_user_model().objects.create_user(username='member-test')

    def test_login_uses_simpleui_and_simplified_chinese(self):
        response = self.client.get(reverse('admin:login'), HTTP_ACCEPT_LANGUAGE='en-US')
        self.assertTemplateUsed(response, 'admin/login.html')
        self.assertContains(response, 'simpleui-form')
        self.assertContains(response, '<html lang="zh-hans"')
        self.assertContains(response, '同频 Campus 管理后台')
        self.assertContains(response, '登录')
        self.assertContains(response, 'csrfmiddlewaretoken')
        self.assertContains(response, '/static/admin/simpleui-x/js/login.js')
        self.assertNotContains(response, 'cdn.jsdelivr.net')

    def test_superuser_can_login_and_use_admin_pages(self):
        response = self.client.post(reverse('admin:login'), {
            'username': 'admin-test', 'password': 'Test-only-8v$93k', 'next': '/admin/'})
        self.assertRedirects(response, reverse('admin:index'))
        response = self.client.get(reverse('admin:index'))
        self.assertContains(response, '同频 Campus 管理后台')
        self.assertContains(response, '/static/admin/simpleui-x/locale/zh-hans.js')
        self.assertNotContains(response, 'analysis.js')
        for path in (reverse('admin:auth_user_changelist'),
                     reverse('admin:auth_user_change', args=[self.admin.pk]),
                     reverse('admin:auth_group_changelist'), reverse('admin:password_change')):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 200)

    def test_regular_member_has_no_admin_access(self):
        self.client.force_login(self.member)
        self.assertRedirects(self.client.get('/admin/'), '/admin/login/?next=/admin/')

    def test_admin_assets_and_translations_are_available_locally(self):
        for asset in ('css/login.css', 'js/login.js', 'js/index.js', 'locale/zh-hans.js'):
            with self.subTest(asset=asset):
                self.assertTrue(finders.find('admin/simpleui-x/' + asset))
        self.assertTrue(settings.SIMPLEUI_STATIC_OFFLINE)
        self.assertFalse(settings.SIMPLEUI_ANALYSIS)
        self.assertFalse(settings.SIMPLEUI_HOME_INFO)

    def test_only_admin_allows_same_origin_frames(self):
        self.assertIn('django.middleware.clickjacking.XFrameOptionsMiddleware', settings.MIDDLEWARE)
        self.assertEqual(self.client.get('/admin/login/')['X-Frame-Options'], 'SAMEORIGIN')
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get('/admin/auth/user/')['X-Frame-Options'], 'SAMEORIGIN')
        for path in ('/', '/api/v1/health/', '/missing-page/'):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path)['X-Frame-Options'], 'DENY')
