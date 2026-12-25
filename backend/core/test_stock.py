import uuid
from importlib import import_module
from types import SimpleNamespace
from django.apps import apps
from django.db import connection
from django.utils import timezone
from django.contrib.auth import get_user_model
from django.test import TestCase,override_settings
from .models import Warehouse,Product,Unit,Category,Packaging,StockBalance,StockDocument,StockLedger,StockAlertEpisode,EmployeeProfile

@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class StockTests(TestCase):
    def setUp(self):
        self.owner=get_user_model().objects.create_superuser("owner",password="Password-123!")
        self.client.force_login(self.owner)
        self.w=Warehouse.objects.get(name="Dépôt principal")
        self.other=Warehouse.objects.create(name="Annexe")
        self.p=Product.objects.create(name="Ampoule",reference="A-1",unit=Unit.objects.get(code="PCS"),category=Category.objects.get(name="Général"),low_stock_threshold=10)
        self.pack=Packaging.objects.create(product=self.p,name="Carton",factor=100)
    def post(self,path,data):
        return self.client.post("/api/stock/"+path,data,content_type="application/json")
    def submit(self,kind,qty,warehouse=None,dest=None,pack=None,key=None,extra=None):
        lines=[{"product_id":self.p.pk,"quantity":qty,"packaging_id":pack.pk if pack else None}]
        if extra:lines+=extra
        return self.post("documents/",{"request_key":str(key or uuid.uuid4()),"kind":kind,"warehouse_id":(warehouse or self.w).pk,"destination_id":dest.pk if dest else None,"note":"Test mouvement","lines":lines})
    def make(self,*args,**kwargs):
        r=self.submit(*args,**kwargs);self.assertEqual(r.status_code,201,r.content);return r.json()["document"]["id"]
    def review(self,pk,action="validate",reason=""):
        return self.post(f"documents/{pk}/review/",{"action":action,"reason":reason})
    def stock(self,w=None,p=None):
        return StockBalance.objects.filter(warehouse=w or self.w,product=p or self.p).values_list("quantity",flat=True).first() or 0
    def test_entry_conversion_and_idempotency(self):
        key=uuid.uuid4();pk=self.make("entry","1",pack=self.pack,key=key)
        self.assertEqual(self.stock(),0)
        self.assertEqual(self.submit("entry","1",pack=self.pack,key=key).json()["document"]["id"],pk)
        self.assertEqual(self.review(pk).status_code,200);self.assertEqual(self.review(pk).status_code,200)
        self.assertEqual(self.stock(),100);self.assertEqual(StockLedger.objects.count(),1)
    def test_transfer_and_negative_rollback(self):
        self.review(self.make("entry","50"))
        pk=self.make("transfer","60",dest=self.other)
        self.assertEqual(self.review(pk).status_code,400)
        self.assertEqual(self.stock(),50);self.assertEqual(self.stock(self.other),0)
        self.assertEqual(StockDocument.objects.get(pk=pk).status,"pending")
        self.assertEqual(self.review(self.make("transfer","30",dest=self.other)).status_code,200)
        self.assertEqual(self.stock(),20);self.assertEqual(self.stock(self.other),30)
    def test_multiline_rollback(self):
        p2=Product.objects.create(name="Câble",reference="B-2",unit=self.p.unit,category=self.p.category)
        self.review(self.make("entry","20"))
        pk=self.make("exit","5",extra=[{"product_id":p2.pk,"quantity":"1"}])
        self.assertEqual(self.review(pk).status_code,400)
        self.assertEqual(self.stock(),20);self.assertEqual(StockLedger.objects.count(),1)
    def test_inventory_stale_and_reject(self):
        self.review(self.make("entry","10"))
        pk=self.make("inventory","8")
        self.review(self.make("entry","5"))
        self.assertEqual(self.review(pk).status_code,400);self.assertEqual(self.stock(),15)
        self.assertEqual(self.review(pk,"reject","Recomptage requis").status_code,200)
        self.assertEqual(self.review(pk).status_code,409)
        self.assertEqual(self.review(self.make("inventory","0")).status_code,200);self.assertEqual(self.stock(),0)
    def test_alert_episode_restarts_per_depot(self):
        self.review(self.make("entry","5"));self.assertEqual(StockAlertEpisode.objects.filter(resolved_at=None,kind="low").count(),1)
        self.review(self.make("exit","5"));self.assertEqual(StockAlertEpisode.objects.filter(resolved_at=None,kind="out").count(),1)
        self.review(self.make("entry","100"));self.assertEqual(StockAlertEpisode.objects.filter(resolved_at=None).count(),0)
        self.review(self.make("exit","100"));self.assertEqual(StockAlertEpisode.objects.filter(kind="out").count(),2)
        self.review(self.make("entry","2", warehouse=self.other))
        self.assertEqual(self.client.get("/api/stock/alerts/").json()["count"],2)
        self.assertEqual(self.client.get(f"/api/stock/alerts/?warehouse={self.other.pk}").json()["total"],1)
    def test_scoped_user(self):
        self.review(self.make("entry","10"));self.review(self.make("entry","10",warehouse=self.other))
        pk=self.make("transfer","1",dest=self.other)
        user=get_user_model().objects.create_user("worker",password="Password-123!")
        profile=EmployeeProfile.objects.create(user=user,role="warehouse",permissions=["stock.view","stock.entry","stock.transfer","stock.validate"],all_warehouses=False,must_change_password=False)
        profile.warehouses.set([self.w]);self.client.force_login(user)
        self.assertEqual(self.client.get("/api/stock/balances/").json()["total"],1)
        self.assertEqual(self.client.get(f"/api/stock/documents/{pk}/").status_code,404)
        self.assertEqual(self.submit("entry","1",warehouse=self.other).status_code,400)
        self.assertEqual(self.submit("transfer","1",dest=self.other).status_code,400)
        self.assertEqual(self.review(pk).status_code,404)
        self.assertEqual(self.post("threshold/",{"warehouse_id":self.w.pk,"product_id":self.p.pk,"threshold":"2"}).status_code,403)
    def test_validation_and_archive(self):
        self.assertEqual(self.submit("entry","1.5").status_code,400)
        self.assertEqual(self.submit("entry","0").status_code,400)
        self.assertEqual(self.submit("transfer","1",dest=self.w).status_code,400)
        pk=self.make("entry","1")
        self.assertEqual(self.post(f"warehouses/{self.w.pk}/",{"name":self.w.name,"address":"","active":False}).status_code,400)
        self.review(pk)
        self.assertEqual(self.client.post(f"/api/catalog/products/{self.p.pk}/status/",{"active":False},content_type="application/json").status_code,400)
        self.assertEqual(self.post("threshold/",{"warehouse_id":self.w.pk,"product_id":self.p.pk,"threshold":"0"}).status_code,200)
        self.assertEqual(self.client.get("/api/stock/alerts/").json()["count"],0)
    def test_scopes_in_employee_api(self):
        r=self.client.post("/api/employees/",{"username":"vendor","first_name":"Vendor","last_name":"","phone":"","role":"seller","permissions":["stock.view"],"password":"Simple-1234","all_warehouses":False,"warehouse_ids":[self.w.pk]},content_type="application/json")
        self.assertEqual(r.status_code,201,r.content)
        self.assertEqual(r.json()["employee"]["warehouse_ids"],[self.w.pk])

    def test_readable_reference_is_unique_and_legacy_search_survives(self):
        key=uuid.uuid4()
        r=self.submit("exit","1",key=key)
        self.assertEqual(r.status_code,201,r.content)
        document=r.json()["document"]
        expected=f"SOR-{timezone.localtime().year}-{document['id']:06d}"
        self.assertEqual(document["reference"],expected)
        replay=self.submit("exit","1",key=key)
        self.assertEqual(replay.json()["document"]["reference"],expected)
        self.assertEqual(self.client.get("/api/stock/documents/",{"q":expected}).json()["total"],1)
        old=StockDocument.objects.get(pk=document["id"])
        old.reference="STK-"+key.hex.upper()
        old.save(update_fields=["reference"])
        migration=import_module("core.migrations.0007_stock_document_readable_reference")
        migration.readable_references(apps,SimpleNamespace(connection=connection))
        old.refresh_from_db()
        self.assertEqual(old.reference,expected)
        self.assertEqual(old.legacy_reference,"STK-"+key.hex.upper())
        self.assertEqual(old.request_key,key)
        self.assertEqual(self.client.get("/api/stock/documents/",{"q":old.legacy_reference}).json()["total"],1)
        other=self.make("entry","1")
        self.assertNotEqual(StockDocument.objects.get(pk=other).reference,expected)

    def test_document_preview_requires_print_right_and_warehouse_scope(self):
        from .models import Branding
        Branding.objects.update_or_create(pk=1,defaults={"company_name":"Boutique Hama","phone":"70000000","address":"Bamako"})
        pk=self.make("entry","1",pack=self.pack)
        url=f"/api/stock/documents/{pk}/preview/"
        preview=self.client.get(url)
        self.assertEqual(preview.status_code,200)
        self.assertEqual(preview.json()["branding"]["phone"],"70000000")
        self.assertEqual(preview.json()["document"]["lines"][0]["base_quantity"],"100")
        self.assertEqual(preview.json()["document"]["status"],"pending")
        user=get_user_model().objects.create_user("printer",password="Password-123!")
        profile=EmployeeProfile.objects.create(user=user,role="warehouse",permissions=["stock.view"],all_warehouses=False,must_change_password=False)
        profile.warehouses.set([self.w]);self.client.force_login(user)
        self.assertEqual(self.client.get(url).status_code,403)
        profile.permissions=["stock.view","documents.print"];profile.save()
        self.assertEqual(self.client.get(url).status_code,200)
        profile.warehouses.set([self.other])
        self.assertEqual(self.client.get(url).status_code,404)
