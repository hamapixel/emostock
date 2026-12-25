import uuid
from datetime import timedelta
from decimal import Decimal
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.utils import timezone
from .models import (CashSession,CashMovement,Customer,EmployeeProfile,Product,Warehouse,Unit,Category,Packaging,CatalogBarcode,Sale,SalePayment,StockBalance,StockDocument,StockLedger)
from .permissions import ROLE_DEFAULTS

@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class SaleTests(TestCase):
    def setUp(self):
        self.owner=get_user_model().objects.create_superuser("owner",password="Password-123!")
        self.client.force_login(self.owner)
        self.w=Warehouse.objects.get(name="Dépôt principal")
        self.p=Product.objects.create(name="Ampoule LED",reference="A",unit=Unit.objects.get(code="PCS"),category=Category.objects.get(name="Général"),sale_price=600)
        self.carton=Packaging.objects.create(product=self.p,name="Carton",factor=100,sale_price=55000)
        self.pq=Packaging.objects.create(product=self.p,name="PQ",factor=12)
        CatalogBarcode.objects.create(product=self.p,code="1234")
        CatalogBarcode.objects.create(packaging=self.carton,code="5678")
        self.b=StockBalance.objects.create(warehouse=self.w,product=self.p,quantity=1000)
        self.c=self.post("/api/sales/customers/",{"name":"Aly","phone":"70000000"}).json()["customer"]["id"]
    def post(self,path,data):return self.client.post(path,data,content_type="application/json")
    def open(self):
        r=self.post("/api/cash/open/",{"request_key":str(uuid.uuid4()),"opening_amount":"100000"})
        self.assertEqual(r.status_code,201,r.content)
        return r.json()["session"]["id"]
    def payload(self,qty="100",price="600",**extra):
        return {"request_key":str(uuid.uuid4()),"warehouse_id":self.w.pk,"lines":[{"product_id":self.p.pk,"quantity":qty,"unit_price":price}],"payment_mode":"full","payment_method":"cash",**extra}
    def sell(self,data,code=201):
        r=self.post("/api/sales/documents/",data);self.assertEqual(r.status_code,code,r.content)
        return r.json().get("sale")
    def get_cash(self,pk):return self.client.get(f"/api/cash/sessions/{pk}/").json()["session"]["summary"]
    def stock(self):self.b.refresh_from_db();return self.b.quantity
    def test_atomic_paid_sale_and_replay(self):
        pk=self.open();data=self.payload();s=self.sell(data)
        self.assertEqual(s["total"],"60000");self.assertEqual(s["paid"],"60000");self.assertEqual(s["balance"],"0")
        self.assertTrue(s["reference"].startswith("FAC-"))
        self.assertEqual(self.stock(),900)
        self.assertEqual(self.get_cash(pk)["expected"],"160000")
        self.assertEqual(self.get_cash(pk)["categories"]["sale_payment"],"60000")
        self.assertEqual(self.sell(data,200)["id"],s["id"])
        self.assertEqual(Sale.objects.count(),1);self.assertEqual(SalePayment.objects.count(),1)
        self.assertEqual(StockLedger.objects.count(),1);self.assertEqual(CashMovement.objects.count(),1)
        self.assertEqual(self.client.get(f"/api/sales/documents/{s['id']}/preview/").status_code,200)
    def test_stock_and_cash_roll_back(self):
        self.sell(self.payload(),400)
        self.assertEqual(self.stock(),1000);self.assertEqual(StockDocument.objects.count(),0)
        pk=self.open()
        self.sell(self.payload("1001"),400);self.assertEqual(self.stock(),1000)
        self.assertEqual(Sale.objects.count(),0);self.assertEqual(CashMovement.objects.count(),0)
        CashSession.objects.filter(pk=pk).update(business_date=timezone.localdate()-timedelta(days=1))
        self.sell(self.payload(customer_id=self.c,payment_mode="credit"),400)
        self.assertEqual(StockDocument.objects.count(),0)
    def test_separate_invoices_and_payments(self):
        pk=self.open()
        a=self.sell(self.payload("10",customer_id=self.c,payment_mode="half"))
        b=self.sell(self.payload("5",customer_id=self.c,payment_mode="credit"))
        c=self.sell(self.payload("2",customer_id=self.c,payment_mode="custom",payment_amount="200",payment_method="mobile"))
        self.assertEqual((a["paid"],a["balance"],b["paid"],b["balance"],c["balance"]),("3000","3000","0","3000","1000"))
        d=self.client.get(f"/api/sales/customers/{self.c}/").json()
        self.assertEqual(d["stats"],{"total":"10200","paid":"3200","balance":"7000"})
        self.assertEqual(d["total"],3)
        self.assertEqual(self.get_cash(pk)["expected"],"103000")
        self.assertEqual(self.get_cash(pk)["incoming"],"3200")
        self.sell(self.payload("1",payment_mode="credit"),400)
        self.sell(self.payload("1",customer_id=self.c,payment_mode="custom",payment_amount="601"),400)
        self.assertEqual(Sale.objects.count(),3)
    def test_invoice_conversion_exact_and_no_split(self):
        self.open()
        for n,u,q,price in [(100,"Carton","1","60000"),(200,"Carton","2","60000"),(105,"PCS","105","600"),(108,"PCS","108","600"),(24,"PQ","2","7200"),(13,"PCS","13","600")]:
            s=self.sell(self.payload(str(n)));l=s["lines"][0]
            self.assertEqual((l["invoice_unit"],l["invoice_quantity"],l["invoice_unit_price"]),(u,q,price))
            self.assertEqual(Decimal(l["line_total"]),Decimal(q)*Decimal(price))
    def test_pack_price_and_stock_aggregate(self):
        self.open()
        lines=[{"product_id":self.p.pk,"packaging_id":self.carton.pk,"quantity":"1","unit_price":"55000"},{"product_id":self.p.pk,"packaging_id":self.pq.pk,"quantity":"2","unit_price":"7200"}]
        s=self.sell(self.payload(lines=lines))
        self.assertEqual(self.stock(),876);self.assertEqual(s["total"],"69400")
        self.assertEqual(StockLedger.objects.count(),1)
        self.assertEqual(self.client.get(f"/api/sales/products/?warehouse={self.w.pk}&q=5678").json()["items"][0]["id"],self.p.pk)
        self.assertEqual(self.client.get(f"/api/sales/products/?warehouse={self.w.pk}&q=1234").json()["items"][0]["stock"],"876")
    def test_seller_scope_and_authorized_price(self):
        a=get_user_model().objects.create_user("a",password="Password-123!")
        profile=EmployeeProfile.objects.create(user=a,role="seller",permissions=ROLE_DEFAULTS["seller"],all_warehouses=False,must_change_password=False)
        profile.warehouses.add(self.w)
        self.open();old=self.sell(self.payload("2"))
        self.client.force_login(a);self.open()
        self.sell(self.payload("1","999"),400)
        self.sell(self.payload("1",discount="1"),400)
        mine=self.sell(self.payload("1"))
        self.assertEqual(self.client.get("/api/sales/documents/").json()["total"],1)
        self.assertEqual(self.client.get(f"/api/sales/documents/{old['id']}/").status_code,404)
        self.assertEqual(self.client.get(f"/api/sales/documents/{mine['id']}/").status_code,200)
        other=Warehouse.objects.create(name="Autre dépôt")
        self.sell(self.payload("1",warehouse_id=other.pk),400)
        self.client.force_login(self.owner)
        result=self.client.get(f"/api/sales/documents/?seller={a.pk}").json()
        self.assertEqual(result["total"],1)
        self.assertEqual(result["stats"]["total"],"600")
    def test_customer_edit_and_archiving(self):
        self.open();self.sell(self.payload("1",customer_id=self.c,payment_mode="credit"))
        r=self.post(f"/api/sales/customers/{self.c}/",{"name":"Aly modifié","active":False})
        self.assertEqual(r.status_code,400)
        r=self.post(f"/api/sales/customers/{self.c}/",{"name":"Aly modifié","active":True})
        self.assertEqual(r.status_code,200)
        self.assertEqual(Sale.objects.get().customer_name,"Aly")
    def test_decimal_rounding_and_unrepresentable_conversion(self):
        self.open()
        s=self.sell(self.payload(lines=[{"product_id":self.p.pk,"packaging_id":self.carton.pk,"quantity":"1.05","unit_price":"55001"}]))
        l=s["lines"][0]
        self.assertEqual(l["base_quantity"],"105")
        self.assertEqual((l["invoice_unit"],l["invoice_quantity"],l["line_total"]),("Carton","1.05","57751"))
        self.sell(self.payload("0.1"),400)
