"""P13: receivable summaries and notification permission boundaries."""
import uuid
from datetime import timedelta
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.utils import timezone
from .models import CashSession, EmployeeProfile, Product, Warehouse, Unit, Category, StockBalance, StockAlertEpisode
from .permissions import ROLE_DEFAULTS


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class P13Tests(TestCase):
    def setUp(self):
        self.owner = get_user_model().objects.create_superuser("owner-p13", password="Password-123!")
        self.main = Warehouse.objects.get(name="Dépôt principal")
        self.other = Warehouse.objects.create(name="Autre dépôt")
        self.product = Product.objects.create(name="Ampoule", reference="P13", unit=Unit.objects.get(code="PCS"), category=Category.objects.get(name="Général"), sale_price=600)
        for w in (self.main, self.other):
            StockBalance.objects.create(warehouse=w, product=self.product, quantity=100)
        self.seller = get_user_model().objects.create_user("seller-p13", password="Password-123!")
        self.profile = EmployeeProfile.objects.create(user=self.seller, role="seller", permissions=list(set(ROLE_DEFAULTS["seller"]) | {"stock.view"}), all_warehouses=False, must_change_password=False)
        self.profile.warehouses.add(self.main)
        self.client.force_login(self.owner)

    def post(self, path, data, status=201):
        r = self.client.post(path, data, content_type="application/json")
        self.assertEqual(r.status_code, status, r.content)
        return r.json()

    def open_cash(self):
        return self.post("/api/cash/open/", {"request_key":str(uuid.uuid4()), "opening_amount":"0"})["session"]["id"]

    def customer(self, name):
        return self.post("/api/sales/customers/", {"name":name})["customer"]["id"]

    def sell(self, customer, warehouse, qty, mode):
        return self.post("/api/sales/documents/", {"request_key":str(uuid.uuid4()),"warehouse_id":warehouse.pk,"customer_id":customer,"lines":[{"product_id":self.product.pk,"quantity":str(qty),"unit_price":"600"}],"payment_mode":mode,"payment_method":"cash"})["sale"]

    def test_debtors_summary_scope_search_and_payment(self):
        self.open_cash()
        a, b, c = (self.customer(n) for n in ("Aly", "Binta", "Cissé"))
        invoice = self.sell(a, self.main, 2, "half")
        self.sell(b, self.main, 3, "credit")
        self.sell(c, self.other, 10, "credit")
        self.sell(a, self.main, 1, "full")
        path = "/api/sales/customers/?debt=true"
        self.assertEqual(self.client.get(path).json()["debt_summary"], {"balance":"8400","invoices":3,"debtors":3})
        self.client.force_login(self.seller)
        r = self.client.get(path).json()
        self.assertEqual(r["debt_summary"], {"balance":"2400","invoices":2,"debtors":2})
        self.assertEqual({i["id"] for i in r["items"]}, {a,b})
        row = next(i for i in r["items"] if i["id"] == a)
        self.assertEqual(row["due_count"], 1)
        self.assertTrue(row["oldest_due"])
        self.assertEqual(self.client.get(path+"&q=Al&").json()["debt_summary"], {"balance":"600","invoices":1,"debtors":1})
        self.open_cash()
        self.post(f"/api/sales/documents/{invoice['id']}/payment/", {"request_key":str(uuid.uuid4()),"amount":"600","method":"cash"})
        r = self.client.get(path).json()
        self.assertEqual(r["debt_summary"], {"balance":"1800","invoices":1,"debtors":1})
        self.assertEqual([i["id"] for i in r["items"]], [b])
        self.profile.permissions = ["stock.view"]
        self.profile.save()
        self.assertEqual(self.client.get(path).status_code, 403)

    def test_notification_scope_details_and_no_cache(self):
        owner_cash = self.open_cash()
        self.client.force_login(self.seller)
        seller_cash = self.open_cash()
        CashSession.objects.filter(pk__in=[owner_cash,seller_cash]).update(business_date=timezone.localdate()-timedelta(days=1))
        for w in (self.main,self.other):
            b = StockBalance.objects.get(warehouse=w,product=self.product)
            b.quantity=0
            b.save(update_fields=["quantity"])
            StockAlertEpisode.objects.create(balance=b,kind="out")
        url = "/api/notifications/"
        r = self.client.get(url)
        self.assertEqual(r.status_code,200,r.content)
        self.assertIn("no-store",r["Cache-Control"])
        self.assertEqual(r.json()["stock"]["count"],1)
        self.assertEqual(r.json()["stock"]["items"][0]["warehouse"],self.main.name)
        self.assertEqual(r.json()["cash"]["count"],1)
        self.assertEqual(r.json()["cash"]["items"][0]["id"],seller_cash)
        self.client.force_login(self.owner)
        r = self.client.get(url).json()
        self.assertEqual(r["stock"]["count"],2)
        self.assertEqual(r["cash"]["count"],2)
        self.client.force_login(self.seller)
        self.profile.permissions=["clients.view"]
        self.profile.save()
        self.assertEqual(self.client.get(url).status_code,403)
        self.client.logout()
        self.assertEqual(self.client.get(url).status_code,403)
