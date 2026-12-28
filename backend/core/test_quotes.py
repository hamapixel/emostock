import uuid
from datetime import timedelta
from decimal import Decimal
from django.contrib.auth import get_user_model
from django.test import TestCase,override_settings
from django.utils import timezone
from .models import (CashMovement,CashSession,Customer,EmployeeProfile,Product,Warehouse,Unit,Category,Packaging,Quote,Sale,StockBalance,StockDocument,StockLedger,SalePayment)
from .permissions import ROLE_DEFAULTS

@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class QuoteTests(TestCase):
    def setUp(self):
        self.owner=get_user_model().objects.create_superuser("owner",password="Password-123!")
        self.client.force_login(self.owner)
        self.w=Warehouse.objects.get(name="Dépôt principal")
        self.p=Product.objects.create(name="Ampoule",reference="L",unit=Unit.objects.get(code="PCS"),category=Category.objects.get(name="Général"),sale_price=600)
        self.pack=Packaging.objects.create(product=self.p,name="Carton",factor=100,sale_price=50000)
        self.b=StockBalance.objects.create(warehouse=self.w,product=self.p,quantity=1000)
        self.c=self.post("/api/sales/customers/",{"name":"Aly","phone":"70000000"}).json()["customer"]["id"]
    def post(self,path,data):return self.client.post(path,data,content_type="application/json")
    def payload(self,qty="100",price="600",**extra):
        return {"request_key":str(uuid.uuid4()),"warehouse_id":self.w.pk,"customer_id":self.c,"lines":[{"product_id":self.p.pk,"quantity":qty,"unit_price":price}],"valid_until":(timezone.localdate()+timedelta(days=30)).isoformat(),**extra}
    def quote(self,data=None,code=201):
        r=self.post("/api/quotes/",data or self.payload());self.assertEqual(r.status_code,code,r.content)
        return r.json().get("quote")
    def open(self):
        r=self.post("/api/cash/open/",{"request_key":str(uuid.uuid4()),"opening_amount":"100000"});self.assertEqual(r.status_code,201,r.content);return r.json()["session"]["id"]
    def convert(self,q,code=201,**kw):
        data={"request_key":str(uuid.uuid4()),"version":q["version"],"payment_mode":"full","payment_method":"cash",**kw}
        r=self.post(f"/api/quotes/{q['id']}/convert/",data);self.assertEqual(r.status_code,code,r.content);return r.json()
    def stock(self):self.b.refresh_from_db();return self.b.quantity
    def seller(self,username,rights=None,all_warehouses=False):
        a=get_user_model().objects.create_user(username,password="Password-123!")
        e=EmployeeProfile.objects.create(user=a,role="seller",permissions=rights if rights is not None else ROLE_DEFAULTS["seller"],all_warehouses=all_warehouses,must_change_password=False);e.warehouses.add(self.w);return a
    def test_quote_no_stock_or_cash_and_frozen_prices(self):
        data=self.payload("1001");q=self.quote(data)
        self.assertEqual(q["total"],"600600");self.assertEqual(q["status"],"open")
        self.assertEqual(self.quote(data,200)["id"],q["id"])
        self.assertEqual(self.stock(),1000)
        self.assertEqual(Quote.objects.count(),1);self.assertEqual(Sale.objects.count(),0);self.assertEqual(CashMovement.objects.count(),0);self.assertEqual(StockDocument.objects.count(),0)
        self.assertEqual(self.client.get(f"/api/quotes/{q['id']}/preview/").status_code,200)
        self.assertEqual(self.client.get(f"/api/quotes/{q['id']}/?editor=true").json()["quote"]["editor_products"][0]["stock"],"1000")
    def test_convert_once_with_exact_snapshot_and_payment(self):
        q=self.quote();self.assertEqual(q["lines"][0]["invoice_unit"],"Carton")
        Product.objects.filter(pk=self.p.pk).update(sale_price=900)
        pk=self.open();r=self.convert(q,payment_mode="half")
        s=r["sale"];self.assertEqual(s["total"],"60000");self.assertEqual(s["paid"],"30000");self.assertEqual(s["balance"],"30000")
        self.assertEqual(s["quote_reference"],q["reference"])
        self.assertEqual(s["lines"][0]["invoice_unit_price"],"60000")
        self.assertEqual(r["quote"]["status"],"converted")
        self.assertEqual(self.stock(),900)
        self.assertEqual(self.convert(q,200)["sale"]["id"],s["id"])
        self.assertEqual(Sale.objects.count(),1);self.assertEqual(StockLedger.objects.count(),1);self.assertEqual(SalePayment.objects.count(),1);self.assertEqual(CashMovement.objects.count(),1)
        cash=self.client.get(f"/api/cash/sessions/{pk}/").json()["session"]["summary"]
        self.assertEqual(cash["expected"],"130000")
    def test_no_cash_or_stock_rollback(self):
        q=self.quote();self.convert(q,400);self.assertEqual(self.stock(),1000);self.assertEqual(StockDocument.objects.count(),0)
        self.open();q2=self.quote(self.payload("1001"));self.convert(q2,400)
        self.assertEqual(self.stock(),1000);self.assertEqual(Quote.objects.get(pk=q2["id"]).status,"open")
        self.assertFalse(Sale.objects.exists());self.assertFalse(CashMovement.objects.exists());self.assertFalse(StockDocument.objects.exists())
    def test_edit_cancel_and_stale_version(self):
        q=self.quote();data=self.payload("2",version=q["version"])
        r=self.post(f"/api/quotes/{q['id']}/",data);self.assertEqual(r.status_code,200,r.content);updated=r.json()["quote"]
        self.assertEqual(updated["total"],"1200");self.assertEqual(updated["version"],2);self.assertEqual(updated["reference"],q["reference"])
        self.assertEqual(self.post(f"/api/quotes/{q['id']}/",data).status_code,400)
        self.open();self.convert(q,400)
        cancelled=self.post(f"/api/quotes/{q['id']}/cancel/",{"version":updated["version"]})
        self.assertEqual(cancelled.status_code,200,cancelled.content);self.assertEqual(cancelled.json()["quote"]["status"],"cancelled")
        self.convert(updated,400)
        self.assertFalse(Sale.objects.exists());self.assertEqual(self.stock(),1000)
    def test_no_expiry_client_and_pay_above_total(self):
        self.quote(self.payload(customer_id=None),400)
        past=timezone.localdate()-timedelta(days=1)
        q=self.quote(self.payload("2",valid_until=past.isoformat()))
        self.assertIsNone(q["valid_until"])
        # Previously recorded expiry dates are ignored, without deleting historical data.
        Quote.objects.filter(pk=q["id"]).update(valid_until=past)
        self.assertEqual(self.client.get("/api/quotes/?status=expired").json()["total"],0)
        self.assertEqual(self.client.get("/api/quotes/?status=open").json()["total"],1)
        self.assertEqual(self.client.get(f"/api/quotes/{q['id']}/").json()["quote"]["status"],"open")
        self.open();self.convert(q,400,payment_mode="custom",payment_amount="1201")
        self.assertEqual(self.convert(q,payment_mode="credit")["sale"]["balance"],"1200")
        self.assertEqual(Quote.objects.get(pk=q["id"]).valid_until,past)
        self.assertFalse(CashMovement.objects.exists())
    def test_scope_and_quote_only_permission(self):
        a=self.seller("a",["quotes.manage"]);b=self.seller("b")
        self.client.force_login(a)
        self.assertEqual(self.client.get("/api/sales/options/").status_code,200)
        self.assertEqual(self.client.get(f"/api/sales/products/?warehouse={self.w.pk}").status_code,200)
        self.assertEqual(self.client.get("/api/sales/customer-options/").status_code,200)
        q=self.quote()
        self.convert(q,403)
        self.assertEqual(self.client.get(f"/api/quotes/{q['id']}/preview/").status_code,403)
        self.client.force_login(b)
        self.assertEqual(self.client.get(f"/api/quotes/{q['id']}/").status_code,404)
        self.assertEqual(self.client.get("/api/quotes/").json()["total"],0)
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get("/api/quotes/").json()["total"],1)
        self.assertEqual(self.client.get(f"/api/quotes/{q['id']}/").status_code,200)
    def test_price_and_package_snapshot_not_overwritten_by_payload(self):
        a=self.seller("a");self.client.force_login(a)
        self.quote(self.payload("1","1"),400)
        q=self.quote(self.payload(lines=[{"product_id":self.p.pk,"packaging_id":self.pack.pk,"quantity":"2","unit_price":"50000"}]))
        Packaging.objects.filter(pk=self.pack.pk).update(factor=120,sale_price=60000)
        self.open()
        s=self.convert(q,lines=[{"product_id":self.p.pk,"quantity":"1","unit_price":"1"}],discount="99999")["sale"]
        self.assertEqual(s["total"],"100000");self.assertEqual(s["lines"][0]["base_quantity"],"200");self.assertEqual(self.stock(),800)
    def test_catalog_replacement_keeps_old_quote_and_rejects_obsolete_new_line(self):
        old_line={"product_id":self.p.pk,"packaging_id":self.pack.pk,"quantity":"2","unit_price":"50000"}
        q=self.quote(self.payload(lines=[old_line]))
        endpoint=f"/api/catalog/products/{self.p.pk}/"
        form=self.client.get(endpoint).json()["product"]
        form["expected_updated_at"]=form["updated_at"]
        form["packagings"][0].update(factor="120",sale_price="60000",replace_definition=True)
        r=self.post(endpoint,form);self.assertEqual(r.status_code,200,r.content)
        new=next(p for p in r.json()["product"]["packagings"] if p["active"])
        self.assertNotEqual(new["id"],self.pack.pk)
        self.assertEqual(self.stock(),1000)
        self.quote(self.payload(lines=[old_line]),400)
        q2=self.quote(self.payload(lines=[{**old_line,"packaging_id":new["id"],"unit_price":"60000"}]))
        self.assertEqual(q2["lines"][0]["base_quantity"],"240")
        self.open()
        s=self.convert(q)["sale"]
        self.assertEqual(s["total"],"100000")
        self.assertEqual(s["lines"][0]["base_quantity"],"200")
        self.assertEqual(self.stock(),800)

    def test_search_seller_and_quote_stats_distinct(self):
        q=self.quote(self.payload(lines=[{"product_id":self.p.pk,"quantity":"1","unit_price":"600"},{"product_id":self.p.pk,"quantity":"2","unit_price":"600"}]))
        result=self.client.get("/api/quotes/?q=Ampoule&status=open").json()
        self.assertEqual(result["total"],1);self.assertEqual(result["stats"]["amount"],"1800");self.assertEqual(result["stats"]["open"],1)
        self.assertEqual(self.client.get(f"/api/quotes/?seller={self.owner.pk}").json()["total"],1)
