from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from .models import EmployeeProfile, AuditEvent
from .permissions import has_permission, ROLE_DEFAULTS, ALL_PERMISSIONS

@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class EmployeeTests(TestCase):
    def setUp(self):
        self.owner=get_user_model().objects.create_superuser("owner", password="Secure-owner-25!")
        self.client=Client(enforce_csrf_checks=True)
        self.client.force_login(self.owner)
        self.client.get("/api/bootstrap/")
    def post(self,path,data,client=None):
        c=client or self.client
        return c.post(path,data,content_type="application/json", HTTP_X_CSRFTOKEN=c.cookies["csrftoken"].value)
    def payload(self,username="vendeur1",role="seller"):
        return {"username":username,"first_name":"Mamadou","last_name":"Diallo","phone":"70000000","role":role,"permissions":ROLE_DEFAULTS[role],"password":"Temp-42-stock!"}
    def create(self,username="vendeur1",role="seller"):
        r=self.post("/api/employees/",self.payload(username,role))
        self.assertEqual(r.status_code,201,r.content)
        return r.json()["employee"]
    def employee_client(self):
        c=Client(enforce_csrf_checks=True)
        c.get("/api/bootstrap/")
        return c
    def sign_in(self,username="vendeur1"):
        c=self.employee_client()
        r=self.post("/api/auth/login/",{"username":username,"password":"Temp-42-stock!"},c)
        self.assertEqual(r.json()["challenge"]["stage"],"password_change")
        self.assertIsNone(c.get("/api/bootstrap/").json()["user"])
        r=self.post("/api/auth/change-initial-password/",{"password":"Personal-stock-77!"},c)
        self.assertEqual(r.status_code,200,r.content)
        return c
    def test_create_and_custom_rights(self):
        data=self.create()
        u=get_user_model().objects.get(pk=data["id"])
        self.assertFalse(u.is_superuser);self.assertFalse(u.is_staff)
        self.assertTrue(u.check_password("Temp-42-stock!"))
        self.assertTrue(has_permission(u,"sales.create"))
        self.assertFalse(has_permission(u,"prices.purchase.view"))
        self.assertFalse(has_permission(self.owner,"invented.permission"))
        self.assertTrue(has_permission(self.owner,"sales.create"))
        self.assertTrue(AuditEvent.objects.filter(subject=u,action="employee.created",actor=self.owner).exists())
    def test_duplicate_bad_permissions_and_short_password(self):
        self.create()
        self.assertEqual(self.post("/api/employees/",self.payload("VENDEUR1")).status_code,400)
        data=self.payload("vendeur2");data["permissions"]=["*"]
        self.assertEqual(self.post("/api/employees/",data).status_code,400)
        data=self.payload("vendeur3");data["password"]="A1!b2C?"
        self.assertEqual(self.post("/api/employees/",data).status_code,400)
        self.assertEqual(EmployeeProfile.objects.count(),1)
    def test_filters_pagination_and_details(self):
        one=self.create();self.create("magasin1","warehouse")
        r=self.client.get("/api/employees/?q=maga&role=warehouse").json()
        self.assertEqual(r["total"],1);self.assertEqual(r["stats"]["total"],2)
        self.assertEqual(r["items"][0]["username"],"magasin1")
        r=self.client.get(f"/api/employees/{one['id']}/").json()
        self.assertEqual(r["employee"]["username"],"vendeur1")
        self.assertEqual(r["events"][0]["action"],"employee.created")
        self.assertEqual(self.client.get(f"/api/employees/{self.owner.pk}/").status_code,404)
    def test_temporary_password_then_regular_login_and_restricted_api(self):
        self.create()
        c=self.sign_in()
        boot=c.get("/api/bootstrap/").json()
        self.assertFalse(boot["user"]["is_owner"])
        self.assertIn("sales.create",boot["user"]["permissions"])
        self.assertEqual(c.get("/api/employees/").status_code,403)
        self.assertEqual(self.post("/api/branding/",{},c).status_code,403)
        self.post("/api/auth/logout/",{},c)
        c.get("/api/bootstrap/")
        r=self.post("/api/auth/login/",{"username":"vendeur1","password":"Personal-stock-77!"},c)
        self.assertEqual(r.status_code,200);self.assertEqual(r.json()["user"]["role"],"Vendeur")
    def test_change_permission_revokes_sessions(self):
        e=self.create();c=self.sign_in()
        data=self.payload();data["permissions"]=["products.view"]
        r=self.post(f"/api/employees/{e['id']}/",data)
        self.assertEqual(r.status_code,200,r.content)
        self.assertIsNone(c.get("/api/bootstrap/").json()["user"])
        u=get_user_model().objects.get(pk=e["id"])
        self.assertFalse(has_permission(u,"sales.create"))
        self.assertTrue(has_permission(u,"products.view"))
    def test_deactivate_and_reactivate(self):
        e=self.create();c=self.sign_in()
        self.assertEqual(self.post(f"/api/employees/{e['id']}/status/",{"active":False}).status_code,200)
        self.assertIsNone(c.get("/api/bootstrap/").json()["user"])
        self.assertEqual(self.post("/api/auth/login/",{"username":"vendeur1","password":"Personal-stock-77!"},c).status_code,401)
        self.assertEqual(self.post(f"/api/employees/{e['id']}/status/",{"active":True}).status_code,200)
        self.assertEqual(self.post("/api/auth/login/",{"username":"vendeur1","password":"Personal-stock-77!"},c).status_code,200)
    def test_reset_password_requires_new_selection_and_revokes(self):
        e=self.create();c=self.sign_in()
        r=self.post(f"/api/employees/{e['id']}/password/",{"password":"Reset-stock-89!"})
        self.assertEqual(r.status_code,200)
        self.assertIsNone(c.get("/api/bootstrap/").json()["user"])
        r=self.post("/api/auth/login/",{"username":"vendeur1","password":"Reset-stock-89!"},c)
        self.assertEqual(r.json()["challenge"]["stage"],"password_change")
        self.assertEqual(self.post("/api/auth/change-initial-password/",{"password":"Reset-stock-89!"},c).status_code,400)
        self.assertEqual(self.post("/api/auth/change-initial-password/",{"password":"Chosen-stock-89!"},c).status_code,200)
    def test_owner_and_unauthenticated_protection(self):
        self.assertEqual(self.post(f"/api/employees/{self.owner.pk}/status/",{"active":False}).status_code,404)
        self.assertFalse(get_user_model().objects.filter(pk=self.owner.pk,is_active=False).exists())
        c=self.employee_client()
        self.assertEqual(c.get("/api/employees/options/").status_code,403)
        self.assertEqual(self.post("/api/employees/",self.payload(),c).status_code,403)
    def test_password_reset_invalidates_old_pending_challenge(self):
        e=self.create();c=self.employee_client()
        self.post("/api/auth/login/",{"username":"vendeur1","password":"Temp-42-stock!"},c)
        self.post(f"/api/employees/{e['id']}/password/",{"password":"Reset-stock-89!"})
        c.get("/api/bootstrap/")
        self.assertEqual(self.post("/api/auth/change-initial-password/",{"password":"Chosen-stock-89!"},c).status_code,401)
