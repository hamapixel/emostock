import uuid
from datetime import timedelta
from django.contrib.auth import get_user_model
from django.test import TestCase,override_settings
from django.utils import timezone
from .models import CashSession,CashMovement,Supplier,SupplierPayment,PurchaseDocument,StockBalance,EmployeeProfile,Product,Warehouse,Unit,Category

@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class CashTests(TestCase):
    def setUp(self):
        self.owner=get_user_model().objects.create_superuser("owner",password="Password-123!")
        self.client.force_login(self.owner)
        self.w=Warehouse.objects.get(name="Dépôt principal")
        self.p=Product.objects.create(name="Ampoule",reference="A",unit=Unit.objects.get(code="PCS"),category=Category.objects.get(name="Général"))
        self.supplier=Supplier.objects.create(name="Fournisseur")
    def post(self,path,data):
        return self.client.post("/api/cash/"+path,data,content_type="application/json")
    def purchase(self,mode="credit"):
        res=self.client.post("/api/purchases/documents/",{"kind":"receipt","request_key":str(uuid.uuid4()),"supplier_id":self.supplier.pk,"warehouse_id":self.w.pk,"lines":[{"product_id":self.p.pk,"quantity":"10","unit_price":"500"}],"payment_mode":mode,"payment_method":"cash"},content_type="application/json")
        self.assertEqual(res.status_code,201,res.content);return res.json()["document"]
    def validate(self,pk):
        return self.client.post(f"/api/purchases/documents/{pk}/review/",{"action":"validate"},content_type="application/json")
    def pay(self,pk,value,method="cash",key=None):
        return self.client.post(f"/api/purchases/documents/{pk}/payment/",{"request_key":str(key or uuid.uuid4()),"amount":value,"method":method},content_type="application/json")
    def open(self,amount="10000",key=None):
        return self.post("open/",{"request_key":str(key or uuid.uuid4()),"opening_amount":amount})
    def movement(self,pk,kind,amount,method="cash",key=None):
        return self.post(f"sessions/{pk}/movement/",{"kind":kind,"amount":amount,"method":method,"note":"Test","request_key":str(key or uuid.uuid4())})
    def detail(self,pk):return self.client.get(f"/api/cash/sessions/{pk}/").json()
    def close(self,pk,counted,note=""):
        return self.post(f"sessions/{pk}/close/",{"counted_amount":counted,"note":note})
    def worker(self,username,rights):
        user=get_user_model().objects.create_user(username,password="Password-123!")
        EmployeeProfile.objects.create(user=user,role="seller",permissions=rights,must_change_password=False)
        return user
    def test_open_unique_idempotent_and_close(self):
        key=uuid.uuid4();r=self.open("10000",key);self.assertEqual(r.status_code,201,r.content)
        s=r.json()["session"];self.assertEqual(s["summary"]["expected"],"10000")
        self.assertEqual(self.open("10000",key).json()["session"]["id"],s["id"])
        self.assertEqual(self.open().status_code,400)
        self.assertEqual(self.close(s["id"],"9999").status_code,400)
        r=self.close(s["id"],"9999","Écart constaté");self.assertEqual(r.status_code,200,r.content)
        self.assertEqual(r.json()["session"]["difference"],"-1")
        self.assertEqual(self.close(s["id"],"9999").status_code,200)
        self.assertEqual(self.close(s["id"],"10000").status_code,409)
        self.assertEqual(self.open().status_code,400)
        self.assertEqual(self.movement(s["id"],"deposit","500").status_code,400)
    def test_cash_movement_modes_idempotency_and_nonnegative(self):
        pk=self.open("10000").json()["session"]["id"]
        key=uuid.uuid4()
        self.assertEqual(self.movement(pk,"deposit","2000",key=key).status_code,201)
        self.assertEqual(self.movement(pk,"deposit","2000",key=key).status_code,200)
        self.assertEqual(self.movement(pk,"withdrawal","3000").status_code,201)
        self.assertEqual(self.movement(pk,"expense","1000","cash").status_code,201)
        self.assertEqual(self.movement(pk,"expense","20000","bank").status_code,201)
        self.assertEqual(self.movement(pk,"expense","8001","cash").status_code,400)
        s=self.detail(pk)["session"]
        self.assertEqual(s["summary"]["expected"],"8000")
        self.assertEqual(s["summary"]["incoming"],"2000")
        self.assertEqual(s["summary"]["outgoing"],"24000")
        self.assertEqual(CashMovement.objects.count(),4)
    def test_supplier_cash_payment_requires_open_session_and_rolls_back_receipt(self):
        doc=self.purchase("full")
        self.assertEqual(self.validate(doc["id"]).status_code,400)
        self.assertEqual(PurchaseDocument.objects.get(pk=doc["id"]).status,"pending")
        self.assertEqual(SupplierPayment.objects.count(),0)
        self.assertFalse(StockBalance.objects.filter(product=self.p).exists())
        pk=self.open("4000").json()["session"]["id"]
        self.assertEqual(self.validate(doc["id"]).status_code,400)
        self.assertEqual(CashMovement.objects.count(),0)
        self.movement(pk,"deposit","2000")
        r=self.validate(doc["id"]);self.assertEqual(r.status_code,200,r.content)
        self.assertEqual(self.validate(doc["id"]).status_code,200)
        self.assertEqual(SupplierPayment.objects.count(),1)
        self.assertEqual(CashMovement.objects.filter(kind="supplier_payment").count(),1)
        self.assertEqual(self.detail(pk)["session"]["summary"]["expected"],"1000")
        self.assertEqual(StockBalance.objects.get(product=self.p,warehouse=self.w).quantity,10)
    def test_supplier_credit_payment_cash_and_bank(self):
        d=self.purchase()
        self.assertEqual(self.validate(d["id"]).status_code,200)
        self.assertEqual(self.pay(d["id"],"1000").status_code,400)
        pk=self.open("2000").json()["session"]["id"]
        key=uuid.uuid4()
        r=self.pay(d["id"],"1000",key=key);self.assertEqual(r.status_code,201,r.content)
        self.assertEqual(self.pay(d["id"],"1000",key=key).status_code,200)
        self.assertEqual(self.pay(d["id"],"4000","bank").status_code,201)
        self.assertEqual(self.detail(pk)["session"]["summary"]["expected"],"1000")
        self.assertEqual(CashMovement.objects.count(),2)
        self.assertEqual(PurchaseDocument.objects.get(pk=d["id"]).paid,5000)
        self.assertEqual(r.json()["document"]["payments"][0]["cash_reference"],CashSession.objects.get(pk=pk).reference)
    def test_scope_owner_alerts_and_supervised_close(self):
        a=self.worker("vendeur-a",["cash.manage_own","documents.print"])
        b=self.worker("vendeur-b",["cash.manage_own"])
        self.client.force_login(a);pk=self.open("5000").json()["session"]["id"]
        self.assertEqual(self.movement(pk,"expense","1").status_code,403)
        self.assertEqual(self.client.get(f"/api/cash/sessions/{pk}/preview/").status_code,200)
        self.client.force_login(b)
        self.assertEqual(self.client.get(f"/api/cash/sessions/{pk}/").status_code,404)
        self.assertEqual(self.close(pk,"5000").status_code,404)
        self.assertEqual(self.client.get("/api/cash/sessions/").json()["total"],0)
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get("/api/cash/sessions/").json()["total"],1)
        self.assertEqual(self.close(pk,"5000").status_code,400)
        self.assertEqual(self.close(pk,"4990","Contrôle propriétaire").status_code,200)
        self.assertEqual(self.client.get("/api/cash/alerts/").json()["count"],1)
        self.assertEqual(self.post(f"sessions/{pk}/acknowledge/",{}).status_code,200)
        self.assertEqual(self.client.get("/api/cash/alerts/").json()["count"],0)
        self.assertEqual(CashSession.objects.get(pk=pk).closed_by,self.owner)
    def test_overdue_session_blocks_new_day_movements(self):
        pk=self.open("1000").json()["session"]["id"]
        CashSession.objects.filter(pk=pk).update(business_date=timezone.localdate()-timedelta(days=1))
        self.assertEqual(self.open().status_code,400)
        self.assertEqual(self.movement(pk,"deposit","10").status_code,400)
        self.assertEqual(self.client.get("/api/cash/alerts/").json()["count"],1)
        self.assertEqual(self.close(pk,"1000").status_code,200)
        self.assertEqual(self.open().status_code,201)
        self.assertEqual(self.client.get("/api/cash/alerts/").json()["count"],0)
