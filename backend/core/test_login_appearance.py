"""Login background: public read, owner-only writes, safe image conversion."""
import io
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from PIL import Image
from .models import AuditEvent, LoginAppearance, EmployeeProfile


def photo(size=(2400, 1600), color="blue"):
    buffer = io.BytesIO()
    exif = Image.Exif()
    exif[0x010e] = "private metadata"
    Image.new("RGB", size, color).save(buffer, "JPEG", exif=exif)
    return SimpleUploadedFile("boutique.jpg", buffer.getvalue(), content_type="image/jpeg")


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class LoginAppearanceTests(TestCase):
    path = "/api/branding/login-background/"

    def setUp(self):
        self.owner = get_user_model().objects.create_superuser("appearance-owner", password="Strong-test-password-2026")
        self.seller = get_user_model().objects.create_user("appearance-seller", password="Strong-test-password-2026")
        EmployeeProfile.objects.create(user=self.seller, role="seller", permissions=[], must_change_password=False)
        self.client.force_login(self.owner)

    def test_upload_public_preview_resize_and_metadata_removal(self):
        self.assertIsNone(self.client.get("/api/bootstrap/").json()["branding"]["login_background_url"])
        self.assertEqual(self.client.get("/api/login-background/").status_code, 404)
        uploaded = self.client.post(self.path, {"image": photo()})
        self.assertEqual(uploaded.status_code, 200, uploaded.content)
        url = uploaded.json()["login_background_url"]
        self.assertTrue(url.startswith("/api/login-background/?v="))
        self.assertTrue(AuditEvent.objects.filter(action="login_background.updated").exists())
        self.client.logout()
        bootstrap = self.client.get("/api/bootstrap/").json()
        self.assertEqual(bootstrap["branding"]["login_background_url"], url)
        self.assertIsNone(bootstrap["user"])
        self.assertNotIn("company_tax_id", bootstrap["branding"])
        r = self.client.get(url)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r["Content-Type"], "image/jpeg")
        self.assertIn("no-store", r["Cache-Control"])
        self.assertEqual(r["X-Content-Type-Options"], "nosniff")
        with Image.open(io.BytesIO(r.content)) as result:
            self.assertEqual(result.size, (1920,1280))
            self.assertEqual(result.format, "JPEG")
            self.assertEqual(len(result.getexif()), 0)
            self.assertNotIn("icc_profile", result.info)

    def test_no_unauthorized_upload_or_delete_and_csrf(self):
        self.client.post(self.path, {"image": photo((320,200))})
        digest = LoginAppearance.objects.get().content_hash
        for user in (self.seller, None):
            if user:
                self.client.force_login(user)
            else:
                self.client.logout()
            self.assertEqual(self.client.post(self.path, {"image": photo((320,200), "red")}).status_code, 403)
            self.assertEqual(self.client.post(self.path, {"remove":"1"}).status_code, 403)
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.owner)
        self.assertEqual(csrf_client.post(self.path, {"remove":"1"}).status_code, 403)
        self.assertEqual(LoginAppearance.objects.get().content_hash, digest)

    def test_invalid_image_preserves_photo_and_owner_can_remove(self):
        first = self.client.post(self.path, {"image": photo((320,200))}).json()["login_background_url"]
        for invalid in (
            SimpleUploadedFile("fake.jpg", b"not an image", content_type="image/jpeg"),
            SimpleUploadedFile("oversized.jpg", b"x" * (5 * 1024 * 1024 + 1), content_type="image/jpeg"),
        ):
            self.assertEqual(self.client.post(self.path, {"image": invalid}).status_code, 400)
        self.assertEqual(self.client.post(self.path, {"image": photo((320,200)), "remove":"1"}).status_code, 400)
        self.assertEqual(self.client.get("/api/bootstrap/").json()["branding"]["login_background_url"], first)
        updated = self.client.post("/api/branding/", {"app_name":"EMOSTOCK","company_name":"Boutique","phone":"","address":""})
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.json()["branding"]["login_background_url"], first)
        second = self.client.post(self.path, {"image": photo((320,200), "red")}).json()["login_background_url"]
        self.assertNotEqual(first, second)
        self.assertEqual(self.client.post(self.path, {"remove":"1"}).json(), {"login_background_url": None})
        self.assertEqual(self.client.get("/api/login-background/").status_code, 404)
        self.assertTrue(AuditEvent.objects.filter(action="login_background.removed").exists())
