"""Regression checks for private data, CSRF, roles and PWA endpoints."""
import io
import pyotp
from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image
from .models import EmployeeProfile, Sale, Warehouse
from .permissions import ROLE_DEFAULTS


class SecurityBoundaryTests(TestCase):
    def setUp(self):
        self.owner = get_user_model().objects.create_superuser("owner-audit", password="Strong-test-password-2026")

    def test_runner_allows_http_test_client_and_isolates_backup_paths(self):
        self.assertFalse(settings.SECURE_SSL_REDIRECT)
        self.assertEqual(self.client.get("/api/health/").status_code,200)
        self.assertEqual(settings.BACKUP_DIRECTORY.parent,settings.BACKUP_CONTROL_DIRECTORY.parent)
        self.assertTrue(settings.BACKUP_DIRECTORY.parent.name.startswith("emostock-tests-"))
        self.assertTrue(settings.BACKUP_DIRECTORY.is_dir())
        self.assertTrue(settings.BACKUP_CONTROL_DIRECTORY.is_dir())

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

    def test_stale_seller_tab_cannot_write_as_new_owner_session(self):
        seller = get_user_model().objects.create_user("seller-audit", password="Strong-test-password-2026")
        EmployeeProfile.objects.create(user=seller, role="seller", permissions=ROLE_DEFAULTS["seller"], must_change_password=False)
        self.client.force_login(seller)
        response = self.client.get("/api/bootstrap/")
        binding = response["X-Emostock-Session"]
        self.assertEqual(len(binding),64)
        self.assertNotEqual(binding,self.client.session.session_key)
        self.assertEqual(self.client.get("/api/account/profile/", HTTP_X_EMOSTOCK_SESSION=binding).status_code,200)
        # Simulates logout and a login to another account in a second tab:
        # the cookie is shared but the first tab still sends its own binding.
        self.client.logout()
        self.client.force_login(self.owner)
        response = self.client.post("/api/account/profile/", {
            "first_name":"Wrong account","last_name":"","email":"","phone":"",
        },content_type="application/json",HTTP_X_EMOSTOCK_SESSION=binding)
        self.assertEqual(response.status_code,409)
        self.assertEqual(response.json()["code"],"session_changed")
        self.assertIn("no-store",response["Cache-Control"])
        self.owner.refresh_from_db()
        self.assertNotEqual(self.owner.first_name,"Wrong account")
        self.assertEqual(self.client.get("/api/backups/", HTTP_X_EMOSTOCK_SESSION=binding).status_code,409)
        self.assertEqual(self.client.post("/api/sales/documents/", {},content_type="application/json",HTTP_X_EMOSTOCK_SESSION=binding).status_code,409)
        self.assertEqual(Sale.objects.count(),0)
        current=self.client.get("/api/bootstrap/")["X-Emostock-Session"]
        self.assertNotEqual(current,binding)
        self.assertEqual(self.client.get("/api/backups/", HTTP_X_EMOSTOCK_SESSION=current).status_code,200)

    def test_session_binding_changes_after_password_rotation_and_relogin(self):
        self.client.force_login(self.owner)
        binding=self.client.get("/api/bootstrap/")["X-Emostock-Session"]
        changed=self.client.post("/api/account/password/", {
            "current_password":"Strong-test-password-2026",
            "new_password":"Different-good-password-2026!",
            "confirmation":"Different-good-password-2026!",
        },content_type="application/json",HTTP_X_EMOSTOCK_SESSION=binding)
        self.assertEqual(changed.status_code,200)
        rotated=changed["X-Emostock-Session"]
        self.assertNotEqual(binding,rotated)
        self.assertEqual(self.client.get("/api/account/profile/",HTTP_X_EMOSTOCK_SESSION=rotated).status_code,200)
        self.assertEqual(self.client.get("/api/account/profile/",HTTP_X_EMOSTOCK_SESSION=binding).status_code,409)
        logout=self.client.post("/api/auth/logout/",{},content_type="application/json",HTTP_X_EMOSTOCK_SESSION=rotated)
        self.assertEqual(logout.status_code,200)
        self.assertNotIn("X-Emostock-Session",logout)
        self.assertEqual(self.client.get("/api/bootstrap/",HTTP_X_EMOSTOCK_SESSION=rotated).status_code,409)
        self.owner.refresh_from_db()
        self.client.force_login(self.owner)
        self.assertNotEqual(self.client.get("/api/bootstrap/")["X-Emostock-Session"],rotated)

    def test_draft_product_refresh_respects_depot_and_permissions(self):
        warehouse=Warehouse.objects.get(name="Dépôt principal")
        url=f"/api/sales/products/?warehouse={warehouse.pk}&ids=1"
        self.assertEqual(self.client.get(url).status_code,403)
        seller=get_user_model().objects.create_user("restricted-seller")
        profile=EmployeeProfile.objects.create(user=seller,role="seller",permissions=ROLE_DEFAULTS["seller"],all_warehouses=False,must_change_password=False)
        self.client.force_login(seller)
        self.assertEqual(self.client.get(url).status_code,404)
        profile.warehouses.add(warehouse)
        self.assertEqual(self.client.get(url).status_code,200)
        profile.permissions=["products.view"]
        profile.save(update_fields=["permissions"])
        self.assertEqual(self.client.get(url).status_code,403)

    def test_image_decoders_reject_tiff_disguised_as_jpeg(self):
        self.client.force_login(self.owner)
        encoded=io.BytesIO()
        Image.new("RGB",(12,12),"white").save(encoded,format="TIFF")
        def upload():
            return SimpleUploadedFile("fake.jpg",encoded.getvalue(),content_type="image/jpeg")
        response=self.client.post("/api/branding/login-background/",{"image":upload()})
        self.assertEqual(response.status_code,400)
        self.assertIsNone(self.client.get("/api/bootstrap/").json()["branding"]["login_background_url"])
        response=self.client.post("/api/branding/",{"app_name":"EMOSTOCK","company_name":"","phone":"","address":"","logo":upload()})
        self.assertEqual(response.status_code,400)
        self.assertEqual(self.client.get("/api/logo/").status_code,404)

    def test_session_binding_is_issued_only_after_authentication(self):
        strict=Client(enforce_csrf_checks=True)
        bootstrap=strict.get("/api/bootstrap/")
        self.assertNotIn("X-Emostock-Session",bootstrap)
        login=strict.post("/api/auth/login/",{"username":self.owner.username,"password":"Strong-test-password-2026"},content_type="application/json",HTTP_X_CSRFTOKEN=strict.cookies["csrftoken"].value)
        self.assertEqual(login.status_code,200)
        self.assertNotIn("X-Emostock-Session",login)
        self.assertEqual(login.json()["challenge"]["stage"],"enroll")
        code=pyotp.TOTP(login.json()["challenge"]["secret"]).now()
        verified=strict.post("/api/auth/verify/",{"code":code},content_type="application/json",HTTP_X_CSRFTOKEN=strict.cookies["csrftoken"].value)
        self.assertEqual(verified.status_code,200)
        binding=verified["X-Emostock-Session"]
        self.assertEqual(strict.get("/api/bootstrap/",HTTP_X_EMOSTOCK_SESSION=binding)["X-Emostock-Session"],binding)
        self.assertEqual(strict.post("/api/auth/logout/",{},content_type="application/json",HTTP_X_CSRFTOKEN=strict.cookies["csrftoken"].value,HTTP_X_EMOSTOCK_SESSION=binding).status_code,200)
        seller=get_user_model().objects.create_user("binding-seller",password="Different-Strong-password-2026!")
        EmployeeProfile.objects.create(user=seller,role="seller",permissions=ROLE_DEFAULTS["seller"],must_change_password=False)
        signed=strict.post("/api/auth/login/",{"username":seller.username,"password":"Different-Strong-password-2026!"},content_type="application/json",HTTP_X_CSRFTOKEN=strict.cookies["csrftoken"].value)
        self.assertEqual(signed.status_code,200)
        self.assertNotEqual(signed["X-Emostock-Session"],binding)
        self.assertEqual(strict.get("/api/sales/options/",HTTP_X_EMOSTOCK_SESSION=signed["X-Emostock-Session"]).status_code,200)
