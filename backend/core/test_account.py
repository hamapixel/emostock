from django.contrib.auth import get_user_model
from django.test import TestCase, Client
from .models import EmployeeProfile, OwnerContact, OwnerSecurity, AuditEvent
from .security import cipher

class AccountTests(TestCase):
    def setUp(self):
        self.owner=get_user_model().objects.create_superuser("owner",password="Local-Strong-Password-2026!")
        self.employee=get_user_model().objects.create_user("employee",password="Employee-Strong-2026!",first_name="Mamadou")
        self.ep=EmployeeProfile.objects.create(user=self.employee,role="seller",phone="111",permissions=["sales.view_own"],must_change_password=False)
        self.client.force_login(self.owner)
        self.profile={"first_name":"Hama","last_name":"Traoré","phone":"55555","email":"hama@example.com"}
    def test_owner_profile_persists_and_does_not_change_login(self):
        r=self.client.post("/api/account/profile/",{**self.profile,"username":"bad","role":"seller","is_superuser":False},content_type="application/json")
        self.assertEqual(r.status_code,200)
        self.owner.refresh_from_db()
        self.assertEqual(self.owner.get_full_name(),"Hama Traoré")
        self.assertEqual(self.owner.email,self.profile["email"])
        self.assertEqual(self.owner.username,"owner")
        self.assertTrue(self.owner.is_superuser)
        self.assertEqual(OwnerContact.objects.get(user=self.owner).phone,"55555")
        self.assertEqual(r.json()["profile"]["phone"],"55555")
        self.assertEqual(self.client.get("/api/bootstrap/").json()["user"]["name"],"Hama Traoré")
        self.assertTrue(AuditEvent.objects.filter(actor=self.owner,action="account.profile_updated").exists())
    def test_employee_uses_existing_phone_and_cannot_escalate(self):
        self.client.force_login(self.employee)
        r=self.client.post("/api/account/profile/",{**self.profile,"role":"admin","permissions":["*"],"is_superuser":True},content_type="application/json")
        self.assertEqual(r.status_code,200)
        self.ep.refresh_from_db();self.employee.refresh_from_db()
        self.assertEqual(self.ep.phone,"55555")
        self.assertEqual(self.ep.role,"seller")
        self.assertEqual(self.ep.permissions,["sales.view_own"])
        self.assertFalse(self.employee.is_superuser)
        self.assertEqual(r.json()["profile"]["phone"],"55555")
        self.assertFalse(OwnerContact.objects.filter(user=self.employee).exists())
    def test_invalid_profile_and_unauthenticated(self):
        r=self.client.post("/api/account/profile/",{**self.profile,"email":"invalid"},content_type="application/json")
        self.assertEqual(r.status_code,400)
        self.assertFalse(OwnerContact.objects.exists())
        self.client.logout()
        self.assertEqual(self.client.get("/api/account/profile/").status_code,403)
        self.assertEqual(self.client.post("/api/account/password/",{},content_type="application/json").status_code,403)
    def test_password_current_session_kept_other_sessions_invalidated_totp_unchanged(self):
        secret=cipher().encrypt(b"TEST_SECRET").decode()
        sec=OwnerSecurity.objects.create(user=self.owner,secret_encrypted=secret,last_step=100,recovery_hashes=["unchanged"])
        other=Client();other.force_login(self.owner)
        r=self.client.post("/api/account/password/",{"current_password":"Local-Strong-Password-2026!","new_password":"Changed-Good-Password-2026!","confirmation":"Changed-Good-Password-2026!"},content_type="application/json")
        self.assertEqual(r.status_code,200)
        self.owner.refresh_from_db();sec.refresh_from_db()
        self.assertTrue(self.owner.check_password("Changed-Good-Password-2026!"))
        self.assertFalse(self.owner.check_password("Local-Strong-Password-2026!"))
        self.assertEqual(self.client.get("/api/account/profile/").status_code,200)
        self.assertEqual(other.get("/api/account/profile/").status_code,403)
        self.assertEqual(sec.secret_encrypted,secret);self.assertEqual(sec.last_step,100)
        self.assertTrue(AuditEvent.objects.filter(actor=self.owner,action="account.password_changed",details={}).exists())
    def test_password_validation_rate_limit_and_csrf(self):
        bad={"current_password":"incorrect","new_password":"Changed-Good-Password-2026!","confirmation":"Changed-Good-Password-2026!"}
        self.assertEqual(self.client.post("/api/account/password/",{**bad,"confirmation":"different"},content_type="application/json").status_code,400)
        self.assertEqual(self.client.post("/api/account/password/",{"current_password":"Local-Strong-Password-2026!","new_password":"123456","confirmation":"123456"},content_type="application/json").status_code,400)
        for _ in range(7):self.assertEqual(self.client.post("/api/account/password/",bad,content_type="application/json").status_code,400)
        self.assertEqual(self.client.post("/api/account/password/",bad,content_type="application/json").status_code,429)
        strict=Client(enforce_csrf_checks=True);strict.force_login(self.owner)
        self.assertEqual(strict.post("/api/account/password/",bad,content_type="application/json").status_code,403)
        self.owner.refresh_from_db();self.assertTrue(self.owner.check_password("Local-Strong-Password-2026!"))
