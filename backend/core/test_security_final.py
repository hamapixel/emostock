"""Regression checks for private data, CSRF, roles and PWA endpoints."""
from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings


class SecurityBoundaryTests(TestCase):
    def setUp(self):
        self.owner = get_user_model().objects.create_superuser("owner-audit", password="Strong-test-password-2026")

    def test_every_api_response_is_not_cacheable(self):
        for path in ("/api/health/", "/api/manifest/", "/api/bootstrap/", "/api/logo/", "/api/backups/", "/api/document-header/"):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertIn("no-store", response["Cache-Control"])
        self.client.force_login(self.owner)
        for path in ("/api/bootstrap/", "/api/backups/"):
            self.assertIn("no-store", self.client.get(path)["Cache-Control"])

    def test_csrf_login_and_write_require_token(self):
        client = Client(enforce_csrf_checks=True)
        response = client.post("/api/auth/login/", {"username":"owner-audit","password":"Strong-test-password-2026"}, content_type="application/json")
        self.assertEqual(response.status_code,403)
        client.force_login(self.owner)
        self.assertEqual(client.post("/api/branding/", {"app_name":"forbidden"}).status_code,403)
        self.assertEqual(client.post("/api/auth/logout/", {}).status_code,403)

    def test_anonymous_internal_data_not_disclosed(self):
        for path in ("/api/backups/", "/api/document-header/"):
            self.assertIn(self.client.get(path).status_code,(401,403))
        response=self.client.get("/api/bootstrap/")
        self.assertIsNone(response.json()["user"])
        self.assertNotIn("company_tax_id",response.json()["branding"])
        self.assertNotIn("challenge",response.json())

    @override_settings(SESSION_COOKIE_SECURE=True, CSRF_COOKIE_SECURE=True, SECURE_SSL_REDIRECT=True)
    def test_https_requires_secure_cookies_and_redirects_http(self):
        self.assertEqual(self.client.get("/api/health/").status_code,301)
        response=self.client.get("/api/bootstrap/",secure=True)
        self.assertTrue(response.cookies["csrftoken"]["secure"])
        self.assertEqual(response.cookies["csrftoken"]["samesite"],"Lax")
        self.assertEqual(response["X-Frame-Options"],"DENY")
        self.assertEqual(response["X-Content-Type-Options"],"nosniff")
