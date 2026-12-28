import io

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase
from PIL import Image

from .avatars import MAX_BYTES
from .models import AccountAvatar, AuditEvent, EmployeeProfile


def photo(color="red", fmt="JPEG", size=(640, 320)):
    buffer = io.BytesIO()
    Image.new("RGB", size, color).save(buffer, format=fmt)
    return SimpleUploadedFile("photo." + fmt.lower(), buffer.getvalue(), content_type="image/" + fmt.lower())


class AccountAvatarTests(TestCase):
    path = "/api/account/avatar/"

    @classmethod
    def setUpTestData(cls):
        cls.owner = get_user_model().objects.create_superuser("owner", password="Local-Strong-Password!")
        cls.seller = get_user_model().objects.create_user("seller", password="Seller-Strong-Password!")
        EmployeeProfile.objects.create(user=cls.seller, role="seller", permissions=[], must_change_password=False)

    def setUp(self):
        self.client.force_login(self.owner)

    def upload(self, file=None, **extra):
        response = self.client.post(self.path, {"image": file if file is not None else photo(), **extra})
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()["user"]["avatar_url"]

    def test_upload_optimizes_and_strips_metadata_and_bootstrap_uses_version(self):
        self.assertIsNone(self.client.get("/api/bootstrap/").json()["user"]["avatar_url"])
        exif = Image.Exif()
        exif[270] = "private camera metadata"
        buffer = io.BytesIO()
        Image.new("RGB", (640, 320), "red").save(buffer, format="JPEG", exif=exif)
        url = self.upload(SimpleUploadedFile("phone.jpg", buffer.getvalue(), content_type="image/jpeg"))
        self.assertRegex(url, r"^/api/account/avatar/\?v=[a-f0-9]{64}$")
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "image/jpeg")
        self.assertEqual(response["Cache-Control"], "private, no-store")
        self.assertEqual(response["X-Content-Type-Options"], "nosniff")
        with Image.open(io.BytesIO(response.content)) as image:
            self.assertEqual(image.size, (256, 256))
            self.assertEqual(image.format, "JPEG")
            self.assertFalse(image.getexif())
        self.assertEqual(self.client.get("/api/bootstrap/").json()["user"]["avatar_url"], url)
        self.assertEqual(self.client.get("/api/account/profile/").json()["profile"]["user"]["avatar_url"], url)
        self.assertTrue(AuditEvent.objects.filter(actor=self.owner, subject=self.owner, action="account.avatar_updated").exists())

    def test_accounts_isolated_including_forged_user_id_and_stale_session(self):
        owner_url = self.upload()
        old_binding = self.client.get("/api/bootstrap/")["X-Emostock-Session"]
        original = self.client.get(owner_url).content
        self.client.force_login(self.seller)
        self.assertEqual(self.client.get(owner_url, HTTP_X_EMOSTOCK_SESSION=old_binding).status_code, 409)
        self.assertEqual(self.client.post(self.path, {"image": photo()}, HTTP_X_EMOSTOCK_SESSION=old_binding).status_code, 409)
        self.assertEqual(self.client.get(owner_url).status_code, 404)
        seller_url = self.upload(photo("blue", "PNG"), user_id=self.owner.pk)
        self.assertNotEqual(owner_url, seller_url)
        self.assertEqual(self.client.get(owner_url).status_code, 404)
        self.assertNotEqual(self.client.get(self.path).content, original)
        self.assertEqual(bytes(AccountAvatar.objects.get(user=self.owner).image_data), original)
        self.assertEqual(AccountAvatar.objects.count(), 2)
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(owner_url).content, original)

    def test_replace_remove_and_profile_edit_are_independent(self):
        first_url = self.upload()
        second_url = self.upload(photo("green", "WEBP"))
        self.assertNotEqual(first_url, second_url)
        self.assertEqual(self.client.get(first_url).status_code, 404)
        response = self.client.post("/api/account/profile/", {
            "first_name": "Hama", "last_name": "Traoré", "phone": "", "email": "",
        }, content_type="application/json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["profile"]["user"]["avatar_url"], second_url)
        response = self.client.post(self.path, {"remove": "1"})
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.json()["user"]["avatar_url"])
        self.assertEqual(response.json()["user"]["name"], "Hama Traoré")
        self.assertEqual(self.client.get(second_url).status_code, 404)
        self.assertFalse(AccountAvatar.objects.filter(user=self.owner).exists())
        self.assertTrue(AuditEvent.objects.filter(actor=self.owner, action="account.avatar_removed").exists())

    def test_invalid_uploads_leave_existing_photo_unchanged(self):
        url = self.upload()
        original = self.client.get(url).content
        malformed = [
            {"image": SimpleUploadedFile("fake.jpg", b"<svg/>", content_type="image/jpeg")},
            {"image": photo(fmt="TIFF")},
            {"image": SimpleUploadedFile("large.jpg", b"x" * (MAX_BYTES+1), content_type="image/jpeg")},
            {"image": photo(size=(5000, 5000))},
            {"image": [photo(), photo()]},
            {"image": photo(), "remove": "1"},
            {"image": photo(), "other": photo()},
            {},
        ]
        buf = io.BytesIO()
        Image.new("RGB", (16, 16), "red").save(buf, format="PNG", save_all=True, append_images=[Image.new("RGB", (16, 16), "blue")], duration=100, loop=0)
        malformed.append({"image": SimpleUploadedFile("animated.png", buf.getvalue(), content_type="image/png")})
        for data in malformed:
            with self.subTest(fields=list(data)):
                self.assertEqual(self.client.post(self.path, data).status_code, 400)
        self.assertEqual(self.client.get(url).content, original)
        self.assertEqual(AuditEvent.objects.filter(actor=self.owner, action="account.avatar_updated").count(), 1)

    def test_anonymous_initial_password_and_csrf_protections(self):
        self.client.logout()
        self.assertEqual(self.client.get(self.path).status_code, 403)
        self.assertEqual(self.client.post(self.path, {"image": photo()}).status_code, 403)
        EmployeeProfile.objects.filter(user=self.seller).update(must_change_password=True)
        self.client.force_login(self.seller)
        self.assertEqual(self.client.get(self.path).status_code, 403)
        self.assertEqual(self.client.post(self.path, {"image": photo()}).status_code, 403)
        strict = Client(enforce_csrf_checks=True)
        strict.force_login(self.owner)
        self.assertEqual(strict.post(self.path, {"image": photo()}).status_code, 403)
        self.assertFalse(AccountAvatar.objects.exists())
