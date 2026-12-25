import io
from datetime import datetime, timedelta, timezone as utc
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase
from django.utils import timezone
from PIL import Image
import pyotp
from .models import AuditEvent, Branding, OwnerSecurity
from .security import cipher

class FoundationTests(TestCase):
    def setUp(self):
        self.owner = get_user_model().objects.create_superuser("owner", password="A-secure-local-password-1234")
        self.client = Client(enforce_csrf_checks=True)
        self.client.get("/api/bootstrap/")
    def post(self, path, data, client=None, multipart=False):
        c = client or self.client
        token = c.cookies["csrftoken"].value
        if multipart:
            return c.post(path, data, HTTP_X_CSRFTOKEN=token)
        return c.post(path, data, content_type="application/json", HTTP_X_CSRFTOKEN=token)
    def password(self):
        return self.post("/api/auth/login/", {"username":"owner","password":"A-secure-local-password-1234"})
    def enroll(self):
        r=self.password()
        self.assertEqual(r.status_code,200)
        secret=r.json()["challenge"]["secret"]
        code=pyotp.TOTP(secret).at(timezone.now())
        r=self.post("/api/auth/verify/", {"code":code})
        self.assertEqual(r.status_code,200)
        return secret,r.json()["recovery_codes"],code
    def test_brand_public_and_health(self):
        self.assertEqual(self.client.get("/api/health/").json(),{"status":"ok"})
        r=self.client.get("/api/bootstrap/").json()
        self.assertEqual(r["branding"]["app_name"],"EMOSTOCK")
        self.assertNotIn("phone",r["branding"])
        self.assertIsNone(r["user"])
    def test_csrf_required(self):
        r=self.client.post("/api/auth/login/",{"username":"owner","password":"x"})
        self.assertEqual(r.status_code,403)
    def test_invalid_credentials_and_rate_limit(self):
        for _ in range(8):
            r=self.post("/api/auth/login/",{"username":"owner","password":"wrong"})
            self.assertEqual(r.status_code,401)
        self.assertEqual(self.password().status_code,429)
    def test_enrollment_no_user_until_verified(self):
        r=self.password()
        self.assertEqual(r.json()["challenge"]["stage"],"enroll")
        self.assertIsNone(self.client.get("/api/bootstrap/").json()["user"])
        self.assertEqual(self.post("/api/branding/",{"app_name":"Changed"}).status_code,403)
        secret=r.json()["challenge"]["secret"]
        code=pyotp.TOTP(secret).now()
        self.assertEqual(self.post("/api/auth/verify/",{"code":code+"9"}).status_code,401)
        r=self.post("/api/auth/verify/",{"code":code})
        self.assertEqual(r.status_code,200)
        self.assertEqual(len(r.json()["recovery_codes"]),8)
        sec=OwnerSecurity.objects.get(user=self.owner)
        self.assertNotEqual(sec.secret_encrypted,secret)
        self.assertEqual(cipher().decrypt(sec.secret_encrypted.encode()).decode(),secret)
        self.assertEqual(self.client.get("/api/bootstrap/").json()["user"]["username"],"owner")
    def test_new_failed_login_abandons_previous_enrollment(self):
        r=self.password()
        self.assertEqual(r.status_code,200)
        secret=r.json()["challenge"]["secret"]
        r=self.post("/api/auth/login/", {"username":"owner","password":"incorrect"})
        self.assertEqual(r.status_code,401)
        self.assertNotIn("challenge",self.client.get("/api/bootstrap/").json())
        self.assertEqual(self.post("/api/auth/verify/",{"code":pyotp.TOTP(secret).now()}).status_code,401)
        self.assertFalse(OwnerSecurity.objects.filter(user=self.owner).exists())
        self.assertIsNone(self.client.get("/api/bootstrap/").json()["user"])

    @patch("core.views.pyotp.random_base32", return_value="JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP")
    @patch("core.security.timezone.now", return_value=datetime(2026, 1, 1, 12, 0, 15, tzinfo=utc.utc))
    def test_replay_and_recovery_code_single_use(self, clock, _test_secret):
        secret,codes,used_code=self.enroll()
        self.post("/api/auth/logout/",{})
        self.client.get("/api/bootstrap/")
        self.assertEqual(self.password().json()["challenge"]["stage"],"verify")
        # Replay the exact code that was consumed, not a newly generated code.
        self.assertEqual(self.post("/api/auth/verify/",{"code":used_code}).status_code,401)
        clock.return_value += timedelta(seconds=30)
        # A previously consumed code remains rejected even in the grace window.
        self.assertEqual(self.post("/api/auth/verify/",{"code":used_code}).status_code,401)
        fresh_code=pyotp.TOTP(secret).at(clock.return_value)
        self.assertNotEqual(fresh_code,used_code)
        self.assertEqual(self.post("/api/auth/verify/",{"code":fresh_code}).status_code,200)
        self.post("/api/auth/logout/",{})
        self.client.get("/api/bootstrap/")
        self.password()
        self.assertEqual(self.post("/api/auth/verify/",{"code":codes[0]}).status_code,200)
        self.post("/api/auth/logout/",{})
        self.client.get("/api/bootstrap/")
        self.password()
        self.assertEqual(self.post("/api/auth/verify/",{"code":codes[0]}).status_code,401)
    def test_owner_branding_persisted_logo_and_audit(self):
        self.enroll()
        buf=io.BytesIO()
        Image.new("RGB",(40,40),"green").save(buf,format="PNG")
        payload={"app_name":"Barika","company_name":"Boutique","phone":"123","address":"Bamako",
                 "logo":SimpleUploadedFile("brand.png",buf.getvalue(),content_type="image/png")}
        r=self.post("/api/branding/",payload,multipart=True)
        self.assertEqual(r.status_code,200)
        self.assertEqual(Branding.objects.get(pk=1).app_name,"Barika")
        self.assertEqual(self.client.get("/api/logo/")["Content-Type"],"image/png")
        self.assertTrue(AuditEvent.objects.filter(actor=self.owner,action="branding.updated").exists())
        self.assertEqual(self.post("/api/branding/",{"app_name":"","company_name":"","phone":"","address":""}).status_code,400)
        payload["logo"]=SimpleUploadedFile("fake.png",b"not a picture",content_type="image/png")
        self.assertEqual(self.post("/api/branding/",payload,multipart=True).status_code,400)
    def test_non_owner_cannot_sign_in_yet(self):
        get_user_model().objects.create_user("seller",password="A-secure-local-password-1234")
        r=self.post("/api/auth/login/",{"username":"seller","password":"A-secure-local-password-1234"})
        self.assertEqual(r.status_code,401)
