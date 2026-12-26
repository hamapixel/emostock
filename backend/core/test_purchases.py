import uuid
from django.contrib.auth import get_user_model
from django.test import TestCase,override_settings
from .models import Supplier,PurchaseDocument,PurchaseLine,SupplierPayment,StockDocument,StockBalance,StockLedger,Warehouse,Product,Unit,Category,Packaging,EmployeeProfile

@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class PurchaseTests(TestCase):
    def setUp(self):
        self.owner=get_user_model().objects.create_superuser("owner",password="Password-123!")
        self.client.force_login(self.owner)
        opened=self.client.post("/api/cash/open/",{"request_key":str(uuid.uuid4()),"opening_amount":"10000000"},content_type="application/json")
        self.assertEqual(opened.status_code,201,opened.content)
        self.supplier=Supplier.objects.create(name="Fournisseur A")
        self.w=Warehouse.objects.get(name="Dépôt principal")
        self.other=Warehouse.objects.create(name="Second dépôt")
        self.p=Product.objects.create(name="Ampoule",reference="A",unit=Unit.objects.get(code="PCS"),category=Category.objects.get(name="Général"))
        self.pack=Packaging.objects.create(product=self.p,name="Carton",factor=100)
    def post(self,path,data):
        return self.client.post("/api/purchases/"+path,data,content_type="application/json")
    def create(self,kind="order",qty="2",key=None,warehouse=None):
        r=self.post("documents/",{"kind":kind,"request_key":str(key or uuid.uuid4()),"supplier_id":self.supplier.pk,"warehouse_id":(warehouse or self.w).pk,"lines":[{"product_id":self.p.pk,"packaging_id":self.pack.pk,"quantity":qty,"unit_price":"5000"}]})
        self.assertEqual(r.status_code,201,r.content);return r.json()["document"]
    def receive(self,order,qty,key=None):
        return self.post("documents/",{"kind":"receipt","request_key":str(key or uuid.uuid4()),"order_id":order["id"],"lines":[{"order_line_id":order["lines"][0]["id"],"quantity":qty}]})
    def review(self,pk,action="validate",reason=""):
        return self.post(f"documents/{pk}/review/",{"action":action,"reason":reason})
    def balance(self,warehouse=None):
        return StockBalance.objects.filter(warehouse=warehouse or self.w,product=self.p).values_list("quantity",flat=True).first() or 0
    def settle(self,pk,amount,key=None):
        return self.post(f"documents/{pk}/payment/",{"request_key":str(key or uuid.uuid4()),"amount":amount,"method":"cash"})
    def test_order_partial_receipt_and_single_stock_entry(self):
        order=self.create()
        self.assertEqual(order["total"],"10000")
        self.assertEqual(self.balance(),0)
        r=self.receive(order,"1");self.assertEqual(r.status_code,201,r.content)
        receipt=r.json()["document"]
        self.assertEqual(receipt["status"],"pending");self.assertEqual(self.balance(),0)
        self.assertEqual(self.review(receipt["id"]).status_code,200)
        self.assertEqual(self.review(receipt["id"]).status_code,200)
        self.assertEqual(self.balance(),100)
        self.assertEqual(StockLedger.objects.count(),1)
        self.assertEqual(PurchaseDocument.objects.get(pk=order["id"]).status,"partial")
        self.assertEqual(self.receive(order,"2").status_code,400)
        second=self.receive(order,"1").json()["document"]
        self.assertEqual(self.review(second["id"]).status_code,200)
        self.assertEqual(self.balance(),200)
        self.assertEqual(PurchaseDocument.objects.get(pk=order["id"]).status,"received")
        self.assertEqual(self.receive(order,"1").status_code,400)
        self.assertEqual(StockDocument.objects.count(),2)
    def test_pending_reservation_and_reject_release(self):
        order=self.create()
        first=self.receive(order,"2").json()["document"]
        self.assertEqual(self.receive(order,"1").status_code,400)
        self.assertEqual(self.review(order["id"],"cancel","Annuler").status_code,400)
        self.assertEqual(self.review(first["id"],"reject","Erreur de saisie").status_code,200)
        self.assertEqual(self.balance(),0)
        self.assertEqual(self.receive(order,"2").status_code,201)
    def test_direct_purchase_payment_isolation_and_idempotency(self):
        first=self.create(kind="receipt");second=self.create(kind="receipt",qty="1")
        self.assertEqual(self.settle(first["id"],"100").status_code,404)
        self.assertEqual(self.review(first["id"]).status_code,200)
        self.assertEqual(self.review(second["id"]).status_code,200)
        key=uuid.uuid4()
        self.assertEqual(self.settle(first["id"],"3000",key).status_code,201)
        self.assertEqual(self.settle(first["id"],"3000",key).status_code,200)
        over=self.settle(first["id"],"7001")
        self.assertEqual(over.status_code,400)
        self.assertIn("Maximum autorisé : 7000 F",over.json()["detail"])
        self.assertEqual(PurchaseDocument.objects.get(pk=first["id"]).paid,3000)
        self.assertEqual(PurchaseDocument.objects.get(pk=second["id"]).paid,0)
        self.assertEqual(self.settle(first["id"],"7000").status_code,201)
        self.assertEqual(SupplierPayment.objects.count(),2)
        r=self.client.get(f"/api/purchases/suppliers/{self.supplier.pk}/").json()
        self.assertEqual(r["stats"],{"total":"15000","paid":"10000","balance":"5000"})
        debts=self.client.get("/api/purchases/documents/?debts=true").json()
        self.assertEqual(debts["total"],1)
        self.assertEqual(debts["items"][0]["id"],second["id"])
    def test_permission_scope_and_price_masking(self):
        order=self.create()
        other=self.create(warehouse=self.other)
        worker=get_user_model().objects.create_user("warehouse",password="Password-123!")
        profile=EmployeeProfile.objects.create(user=worker,role="warehouse",permissions=["purchases.view","purchases.receive","documents.print"],all_warehouses=False,must_change_password=False)
        profile.warehouses.set([self.w]);self.client.force_login(worker)
        detail=self.client.get(f"/api/purchases/documents/{order['id']}/").json()["document"]
        self.assertNotIn("total",detail);self.assertNotIn("unit_price",detail["lines"][0])
        found=self.client.get("/api/purchases/products/?q=Ampoule").json()["items"][0]
        self.assertNotIn("purchase_price",found);self.assertNotIn("last_purchase",found)
        for pack in found["packagings"]:
            self.assertNotIn("purchase_price",pack)
            self.assertNotIn("suggested_purchase_price",pack)
        self.assertEqual(self.client.get(f"/api/purchases/documents/{other['id']}/").status_code,404)
        self.assertEqual(self.client.get("/api/purchases/documents/?debts=true").status_code,403)
        receipt=self.receive(order,"1").json()["document"]
        self.assertNotIn("total",receipt)
        self.assertEqual(self.review(receipt["id"]).status_code,200)
        self.assertEqual(self.settle(receipt["id"],"100").status_code,403)
        preview=self.client.get(f"/api/purchases/documents/{receipt['id']}/preview/").json()["document"]
        self.assertNotIn("total",preview)
        self.assertEqual(self.balance(),100)
    def test_supplier_archive_active_order_and_validation(self):
        r=self.post("suppliers/",{"name":"fournisseur a"})
        self.assertEqual(r.status_code,409)
        order=self.create()
        self.assertEqual(self.post(f"suppliers/{self.supplier.pk}/",{"name":self.supplier.name,"active":False}).status_code,400)
        self.assertEqual(self.review(order["id"],"cancel","Non livré").status_code,200)
        self.assertEqual(self.post(f"suppliers/{self.supplier.pk}/",{"name":self.supplier.name,"active":False}).status_code,200)
        self.assertEqual(self.receive(order,"1").status_code,400)
    def test_receipt_failure_rolls_back_everything(self):
        receipt=self.create(kind="receipt")
        self.p.active=False;self.p.save(update_fields=["active"])
        self.assertEqual(self.review(receipt["id"]).status_code,400)
        self.assertEqual(StockDocument.objects.count(),0)
        self.assertEqual(self.balance(),0)
        self.assertEqual(PurchaseDocument.objects.get(pk=receipt["id"]).status,"pending")
    def test_references_replay_preview(self):
        key=uuid.uuid4();order=self.create(key=key)
        r=self.post("documents/",{"kind":"order","request_key":str(key),"supplier_id":self.supplier.pk,"warehouse_id":self.w.pk,"lines":[{"product_id":self.p.pk,"quantity":"1","unit_price":"200"}]})
        self.assertEqual(r.status_code,200)
        self.assertEqual(r.json()["document"]["id"],order["id"])
        self.assertTrue(order["reference"].startswith("BCF-"))
        self.assertEqual(self.client.get(f"/api/purchases/documents/{order['id']}/preview/").status_code,200)
    def test_quick_supplier_and_optional_external_reference(self):
        result=self.post("suppliers/",{"name":"Fournisseur express","phone":"70000000"})
        self.assertEqual(result.status_code,201,result.content)
        supplier=result.json()["supplier"]
        d=self.post("documents/",{"kind":"receipt","request_key":str(uuid.uuid4()),"supplier_id":supplier["id"],"warehouse_id":self.w.pk,"lines":[{"product_id":self.p.pk,"quantity":"1","unit_price":"500"}]})
        self.assertEqual(d.status_code,201,d.content)
        document=d.json()["document"]
        self.assertTrue(document["reference"].startswith("ACH-"))
        self.assertEqual(document["supplier_reference"],"")
        self.assertEqual(document["note"],"")
        self.assertEqual(document["supplier"]["id"],supplier["id"])
    def initial_purchase(self,mode,price="500",quantity="10",amount=None):
        return self.post("documents/",{"kind":"receipt","request_key":str(uuid.uuid4()),"supplier_id":self.supplier.pk,"warehouse_id":self.w.pk,"lines":[{"product_id":self.p.pk,"quantity":quantity,"unit_price":price}],"payment_mode":mode,"payment_method":"cash","payment_amount":amount})
    def test_initial_payment_modes_recorded_once_on_validation(self):
        for mode,custom,expected in [("full",None,"5000"),("half",None,"2500"),("custom","1200","1200"),("credit",None,"0")]:
            r=self.initial_purchase(mode,amount=custom);self.assertEqual(r.status_code,201,r.content)
            doc=r.json()["document"]
            self.assertEqual(doc["initial_payment_amount"],expected)
            self.assertEqual(doc["paid"],"0")
            self.assertEqual(doc["status"],"pending")
            self.assertFalse(SupplierPayment.objects.filter(document_id=doc["id"]).exists())
            first=self.review(doc["id"]);self.assertEqual(first.status_code,200,first.content)
            self.assertEqual(first.json()["document"]["paid"],expected)
            self.assertEqual(first.json()["document"]["balance"],str(5000-int(expected)))
            self.assertEqual(self.review(doc["id"]).status_code,200)
            self.assertEqual(SupplierPayment.objects.filter(document_id=doc["id"]).count(),1 if int(expected)>0 else 0)
        self.assertEqual(self.balance(),40)
        self.assertEqual(self.initial_purchase("custom",amount="5001").status_code,400)
    def test_pack_catalog_price_suggestion_and_real_receipt_cost(self):
        from .costs import current_costs
        from decimal import Decimal
        self.p.purchase_price=300;self.p.save(update_fields=["purchase_price"])
        self.pack.purchase_price=27000;self.pack.save(update_fields=["purchase_price"])
        pq=Packaging.objects.create(product=self.p,name="Paquet",factor=12)
        found=self.client.get("/api/purchases/products/?q=Ampoule").json()["items"][0]
        packs={p["id"]:p for p in found["packagings"]}
        self.assertEqual((packs[self.pack.pk]["purchase_price"],packs[self.pack.pk]["suggested_purchase_price"]),("27000","27000"))
        self.assertEqual((packs[pq.pk]["purchase_price"],packs[pq.pk]["suggested_purchase_price"]),(None,"3600"))
        # The catalogue suggestion never overwrites the actual receipt.
        receipt=self.create(kind="receipt",qty="1")
        self.assertEqual(receipt["total"],"5000")
        self.assertEqual(self.review(receipt["id"]).status_code,200)
        self.assertEqual(self.balance(),100)
        self.pack.refresh_from_db();self.assertEqual(self.pack.purchase_price,27000)
        self.assertEqual(current_costs([self.p.pk])[self.p.pk],Decimal("50"))
        found=self.client.get("/api/purchases/products/?q=Ampoule").json()["items"][0]
        self.assertEqual(found["last_purchase"]["price"],"5000")
        self.assertEqual(found["packagings"][0]["suggested_purchase_price"],"27000")

    def test_latest_purchase_price_and_catalog_history(self):
        self.p.purchase_price=200;self.p.save(update_fields=["purchase_price"])
        first=self.initial_purchase("credit",price="200").json()["document"]
        self.review(first["id"])
        second=self.initial_purchase("credit",price="500").json()["document"]
        self.review(second["id"])
        self.p.refresh_from_db()
        self.assertEqual(self.p.purchase_price,200)
        self.assertEqual(PurchaseLine.objects.get(document_id=first["id"]).unit_price,200)
        found=self.client.get("/api/purchases/products/?q=Ampoule").json()["items"][0]
        self.assertEqual(found["last_purchase"]["price"],"500")
        self.assertEqual(found["purchase_price"],"200")
        order=self.create()
        receipt=self.post("documents/",{"kind":"receipt","request_key":str(uuid.uuid4()),"order_id":order["id"],"lines":[{"order_line_id":order["lines"][0]["id"],"quantity":"1","unit_price":"6000"}]})
        self.assertEqual(receipt.status_code,201,receipt.content)
        self.assertEqual(receipt.json()["document"]["total"],"6000")
        self.assertEqual(PurchaseLine.objects.get(document_id=order["id"]).unit_price,5000)
    def test_initial_payment_authorization_and_atomicity(self):
        r=self.initial_purchase("full")
        doc=r.json()["document"]
        worker=get_user_model().objects.create_user("validator",password="Password-123!")
        EmployeeProfile.objects.create(user=worker,role="warehouse",permissions=["purchases.view","purchases.receive"],must_change_password=False)
        self.client.force_login(worker)
        self.assertEqual(self.review(doc["id"]).status_code,403)
        self.assertEqual(self.balance(),0)
        self.assertEqual(SupplierPayment.objects.count(),0)
        self.client.force_login(self.owner)
        self.assertEqual(self.review(doc["id"]).status_code,200)
        self.assertEqual(self.balance(),10)
