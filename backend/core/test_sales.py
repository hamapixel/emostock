import uuid
from datetime import timedelta
from decimal import Decimal
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.utils import timezone
from .models import (CashSession,CashMovement,Customer,EmployeeProfile,Product,Warehouse,Unit,Category,Packaging,CatalogBarcode,Sale,SalePayment,SaleReturn,SaleReturnLine,StockBalance,StockDocument,StockLedger)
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

    def debt_payment(self,s,amount="100",method="cash",key=None,code=201):
        r=self.post(f"/api/sales/documents/{s['id']}/payment/",{"request_key":key or str(uuid.uuid4()),"amount":amount,"method":method})
        self.assertEqual(r.status_code,code,r.content);return r.json()

    def test_debt_payments_keep_invoices_independent_and_receipts_historical(self):
        pk=self.open()
        a=self.sell(self.payload("10",customer_id=self.c,payment_mode="half"))
        b=self.sell(self.payload("5",customer_id=self.c,payment_mode="credit"))
        p=self.debt_payment(a,"1000");self.assertEqual(p["invoice"]["balance"],"2000")
        self.debt_payment(a,"2000",method="mobile")
        self.assertEqual(Sale.objects.get(pk=b["id"]).paid,0)
        self.assertEqual(Sale.objects.get(pk=a["id"]).paid,6000)
        receipt=self.client.get(f"/api/sales/payments/{p['payment']['id']}/preview/").json()["payment"]
        self.assertEqual((receipt["balance_before"],receipt["balance_after"],receipt["amount"]),("3000","2000","1000"))
        d=self.client.get(f"/api/sales/customers/{self.c}/").json()
        self.assertEqual(d["stats"],{"total":"9000","paid":"6000","balance":"3000"})
        self.assertEqual(self.client.get(f"/api/sales/customers/{self.c}/?payment_status=due").json()["total"],1)
        self.assertEqual(self.client.get(f"/api/sales/customers/{self.c}/payments/").json()["total"],3)
        self.assertEqual(self.client.get(f"/api/sales/customers/{self.c}/payments/?method=mobile").json()["total"],1)
        self.assertEqual(self.get_cash(pk)["categories"],{"sale_payment":"3000","debt_payment":"3000"})
        self.assertEqual(self.get_cash(pk)["expected"],"104000")
        self.assertEqual(self.get_cash(pk)["incoming"],"6000")
        self.assertEqual(self.stock(),985);self.assertEqual(StockLedger.objects.count(),2);self.assertEqual(Sale.objects.count(),2)

    def test_debt_payment_replay_and_overpayment(self):
        pk=self.open();s=self.sell(self.payload("2",customer_id=self.c,payment_mode="credit"))
        key=str(uuid.uuid4())
        self.debt_payment(s,"0",code=400);self.debt_payment(s,"1201",code=400)
        self.debt_payment(s,"1.5",code=400);self.debt_payment(s,"600",method="invalid",code=400)
        first=self.debt_payment(s,"600",key=key)
        repeat=self.debt_payment(s,"600",key=key,code=200)
        self.assertEqual(first,repeat)
        self.debt_payment(s,"500",key=key,code=409)
        self.debt_payment(s,"601",code=400)
        self.debt_payment(s,"600")
        self.debt_payment(s,"1",code=400)
        self.assertEqual(SalePayment.objects.count(),2)
        self.assertEqual(CashMovement.objects.count(),2)
        self.assertEqual(self.get_cash(pk)["incoming"],"1200")
        self.assertEqual(self.stock(),998)

    def test_debt_payment_cross_seller_gives_cash_to_receiver_only(self):
        owner_cash=self.open();s=self.sell(self.payload("2",customer_id=self.c,payment_mode="credit"))
        seller=get_user_model().objects.create_user("receiver",password="Password-123!")
        profile=EmployeeProfile.objects.create(user=seller,role="seller",permissions=ROLE_DEFAULTS["seller"],all_warehouses=False,must_change_password=False);profile.warehouses.add(self.w)
        self.client.force_login(seller)
        self.assertEqual(self.client.get(f"/api/sales/documents/{s['id']}/").status_code,404)
        self.debt_payment(s,"300",code=400)
        seller_cash=self.open()
        result=self.debt_payment(s,"300")
        self.assertEqual(result["payment"]["created_by"],"receiver")
        self.assertEqual(self.get_cash(seller_cash)["categories"],{"debt_payment":"300"})
        self.assertEqual(self.client.get("/api/sales/documents/").json()["total"],0)
        self.assertEqual(self.client.get(f"/api/sales/payments/{result['payment']['id']}/preview/").status_code,200)
        self.client.force_login(self.owner)
        self.assertEqual(self.get_cash(owner_cash)["incoming"],"0")
        self.assertEqual(Sale.objects.get(pk=s["id"]).created_by,self.owner)
        self.assertEqual(Sale.objects.get(pk=s["id"]).paid,300)

    def test_debt_payment_scope_permission_and_stale_cash(self):
        pk=self.open();s=self.sell(self.payload("2",customer_id=self.c,payment_mode="credit"))
        seller=get_user_model().objects.create_user("restricted",password="Password-123!")
        other=Warehouse.objects.create(name="Autre dépôt")
        profile=EmployeeProfile.objects.create(user=seller,role="seller",permissions=ROLE_DEFAULTS["seller"],all_warehouses=False,must_change_password=False);profile.warehouses.add(other)
        self.client.force_login(seller);seller_cash=self.open()
        self.debt_payment(s,"300",code=404)
        profile.warehouses.add(self.w)
        profile.permissions=[v for v in ROLE_DEFAULTS["seller"] if v!="clients.pay"];profile.save()
        self.debt_payment(s,"300",code=403)
        profile.permissions=ROLE_DEFAULTS["seller"];profile.save()
        CashSession.objects.filter(pk=seller_cash).update(business_date=timezone.localdate()-timedelta(days=1))
        self.debt_payment(s,"300",code=400)
        self.client.force_login(self.owner)
        self.assertEqual(Sale.objects.get(pk=s["id"]).paid,0)
        self.assertEqual(self.get_cash(pk)["incoming"],"0")
        self.assertEqual(SalePayment.objects.count(),0)

    def test_debt_filter_and_receipt_scope(self):
        self.open()
        s=self.sell(self.payload("2",customer_id=self.c,payment_mode="credit"))
        self.post("/api/sales/customers/",{"name":"Autre"})
        customers=self.client.get("/api/sales/customers/?debt=true").json()
        self.assertEqual(customers["total"],1);self.assertEqual(customers["items"][0]["balance"],"1200")
        p=self.debt_payment(s,"1200")["payment"]
        self.assertEqual(self.client.get("/api/sales/customers/?debt=true").json()["total"],0)
        seller=get_user_model().objects.create_user("no-scope",password="Password-123!")
        EmployeeProfile.objects.create(user=seller,role="seller",permissions=ROLE_DEFAULTS["seller"],all_warehouses=False,must_change_password=False)
        self.client.force_login(seller)
        self.assertEqual(self.client.get(f"/api/sales/payments/{p['id']}/preview/").status_code,404)
        self.assertEqual(self.client.get(f"/api/sales/customers/{self.c}/payments/").json()["total"],0)

    def return_payload(self,s,rows,method="cash",key=None,expected_code=200):
        r=self.post(f"/api/sales/documents/{s['id']}/return-estimate/",{"lines":rows})
        self.assertEqual(r.status_code,expected_code,r.content)
        if expected_code!=200:return None
        e=r.json()["estimate"]
        return {"request_key":key or str(uuid.uuid4()),"lines":rows,"note":"Retour client","refund_method":method,**{"expected_"+k:e[k] for k in ["total","refund","debt_reduction","balance_after"]}}
    def submit_return(self,s,data,code=201):
        r=self.post(f"/api/sales/documents/{s['id']}/returns/",data)
        self.assertEqual(r.status_code,code,r.content)
        return r.json()

    def test_return_paid_mixed_condition_and_idempotent(self):
        pk=self.open();s=self.sell(self.payload("10",customer_id=self.c))
        rows=[{"line_id":s["lines"][0]["id"],"good":"3","damaged":"2"}]
        data=self.return_payload(s,rows)
        result=self.submit_return(s,data);r=result["return"]
        self.assertEqual((r["total"],r["refund"],r["debt_reduction"]),("3000","3000","0"))
        self.assertEqual((result["sale"]["total"],result["sale"]["paid"],result["sale"]["balance"]),("3000","3000","0"))
        self.assertEqual(result["sale"]["return_state"],"partial")
        self.assertEqual(self.stock(),993)
        self.assertEqual(self.get_cash(pk)["categories"]["sale_refund"],"3000")
        self.assertEqual(self.get_cash(pk)["expected"],"103000")
        self.assertEqual(self.submit_return(s,data,200)["return"]["id"],r["id"])
        self.assertEqual(SaleReturn.objects.count(),1);self.assertEqual(StockLedger.objects.count(),2)
        self.assertEqual(CashMovement.objects.count(),2)
        self.return_payload(s,[{"line_id":s["lines"][0]["id"],"good":"6"}],expected_code=400)
        self.assertEqual(self.client.get(f"/api/sales/returns/{r['id']}/preview/").status_code,200)
        self.assertEqual(self.client.get("/api/sales/returns/?q="+r["reference"]).json()["total"],1)
        self.assertEqual(Sale.objects.get(pk=s["id"]).total,6000)

    def test_return_credit_then_later_payment_and_receipt(self):
        pk=self.open();s=self.sell(self.payload("10",customer_id=self.c,payment_mode="half"))
        other=self.sell(self.payload("2",customer_id=self.c,payment_mode="credit"))
        lid=s["lines"][0]["id"]
        r=self.submit_return(s,self.return_payload(s,[{"line_id":lid,"good":"2"}]))
        self.assertEqual((r["return"]["debt_reduction"],r["return"]["refund"],r["sale"]["balance"]),("1200","0","1800"))
        p=self.debt_payment(s,"1000")["payment"]
        final=self.submit_return(s,self.return_payload(s,[{"line_id":lid,"damaged":"8"}]))
        self.assertEqual((final["return"]["debt_reduction"],final["return"]["refund"],final["sale"]["return_state"]),("800","4000","full"))
        self.assertEqual((final["sale"]["total"],final["sale"]["paid"],final["sale"]["balance"]),("0","0","0"))
        self.assertEqual(self.stock(),990)
        self.assertEqual(Sale.objects.get(pk=other["id"]).balance,1200)
        receipt=self.client.get(f"/api/sales/payments/{p['id']}/preview/").json()["payment"]
        self.assertEqual((receipt["balance_before"],receipt["balance_after"]),("1800","800"))
        d=self.client.get(f"/api/sales/customers/{self.c}/").json()
        self.assertEqual(d["stats"],{"total":"1200","paid":"0","balance":"1200"})
        self.assertEqual(self.client.get("/api/sales/documents/?payment_status=due").json()["total"],1)
        self.assertEqual(self.client.get("/api/sales/documents/?return_state=full").json()["total"],1)
        self.assertEqual(self.get_cash(pk)["expected"],"100000")

    def test_return_rounding_preserves_discount_and_packaging(self):
        self.open()
        s=self.sell(self.payload(lines=[{"product_id":self.p.pk,"packaging_id":self.carton.pk,"quantity":"1","unit_price":"55000"},{"product_id":self.p.pk,"quantity":"3","unit_price":"600"}],discount="333",customer_id=self.c,payment_mode="credit"))
        first,second=s["lines"];total=Decimal(s["total"])
        refunds=[]
        for row in [{"line_id":first["id"],"good":"33"},{"line_id":second["id"],"good":"1"},{"line_id":first["id"],"good":"67"},{"line_id":second["id"],"damaged":"2"}]:
            res=self.submit_return(s,self.return_payload(s,[row]));refunds.append(Decimal(res["return"]["total"]))
        self.assertEqual(sum(refunds),total)
        self.assertEqual(res["sale"]["return_state"],"full")
        self.assertEqual(self.stock(),998)
        self.assertEqual(CashMovement.objects.count(),0)
        self.assertEqual(res["sale"]["balance"],"0")
        self.assertEqual(SaleReturnLine.objects.count(),4)

    def test_return_insufficient_cash_rolls_back_and_stale_estimate(self):
        pk=self.open();s=self.sell(self.payload("2",customer_id=self.c,payment_method="mobile"))
        self.post(f"/api/cash/sessions/{pk}/movement/",{"request_key":str(uuid.uuid4()),"kind":"withdrawal","amount":"100000","note":"Test"})
        rows=[{"line_id":s["lines"][0]["id"],"good":"2"}]
        data=self.return_payload(s,rows)
        self.submit_return(s,data,400)
        self.assertEqual(self.stock(),998);self.assertEqual(SaleReturn.objects.count(),0)
        self.assertEqual(StockLedger.objects.count(),1);self.assertEqual(Sale.objects.get().returned_amount,0)
        data=self.return_payload(s,rows,method="mobile")
        data["expected_total"]="100"
        self.submit_return(s,data,400)
        data=self.return_payload(s,rows,method="mobile")
        self.submit_return(s,data)
        self.assertEqual(self.stock(),1000)
        self.assertEqual(self.get_cash(pk)["expected"],"0")

    def test_return_permissions_and_scope(self):
        self.open();s=self.sell(self.payload("2",customer_id=self.c,payment_mode="credit"))
        rows=[{"line_id":s["lines"][0]["id"],"good":"1"}]
        data=self.return_payload(s,rows)
        seller=get_user_model().objects.create_user("returner",password="Password-123!")
        profile=EmployeeProfile.objects.create(user=seller,role="seller",permissions=ROLE_DEFAULTS["seller"],all_warehouses=False,must_change_password=False);profile.warehouses.add(self.w)
        self.client.force_login(seller)
        self.submit_return(s,data,403)
        profile.permissions=[*ROLE_DEFAULTS["seller"],"sales.return"];profile.save()
        self.submit_return(s,data,404)
        self.client.force_login(self.owner)
        self.submit_return(s,data)
        self.client.force_login(seller)
        self.assertEqual(self.client.get("/api/sales/returns/").json()["total"],0)

    def test_return_bad_quantity_and_credit_without_open_cash(self):
        pk=self.open();s=self.sell(self.payload("2",customer_id=self.c,payment_mode="credit"))
        lid=s["lines"][0]["id"]
        for rows in [[{"line_id":lid,"good":"0"}],[{"line_id":lid,"good":"0.5"}],[{"line_id":lid,"good":"2","damaged":"1"}],[{"line_id":lid,"good":"1"},{"line_id":lid,"damaged":"1"}]]:
            self.return_payload(s,rows,expected_code=400)
        self.post(f"/api/cash/sessions/{pk}/close/",{"counted_amount":"100000","note":""})
        r=self.submit_return(s,self.return_payload(s,[{"line_id":lid,"damaged":"2"}]))
        self.assertIsNone(r["return"]["cash_reference"]);self.assertIsNone(r["return"]["stock_reference"])
        self.assertEqual(self.stock(),998);self.assertEqual(r["sale"]["balance"],"0")
