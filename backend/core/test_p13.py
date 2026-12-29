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

    def test_notification_reads_are_personal_persistent_and_do_not_resolve_stock(self):
        alerts = []
        for warehouse in (self.main, self.other):
            balance = StockBalance.objects.get(warehouse=warehouse, product=self.product)
            alerts.append(StockAlertEpisode.objects.create(balance=balance, kind="low"))
        visible, hidden = alerts
        url = "/api/notifications/"
        mark = url + "read/"
        self.client.force_login(self.seller)
        self.assertEqual(self.client.get(url).json()["unread_count"], 1)
        self.post(mark, {"source":"stock","id":hidden.pk}, status=404)
        self.post(mark, {"source":"stock","id":visible.pk}, status=200)
        self.post(mark, {"source":"stock","id":visible.pk}, status=200)
        from .models import NotificationRead
        self.assertEqual(NotificationRead.objects.filter(user=self.seller).count(),1)
        visible.refresh_from_db()
        self.assertIsNone(visible.resolved_at)
        self.assertEqual(self.client.get(url).json()["unread_count"],0)
        response=self.client.get(url+"?view=read")
        self.assertIn("no-store",response["Cache-Control"])
        read=response.json()["stock"]["items"][0]
        self.assertEqual(read["id"],visible.pk)
        self.assertTrue(read["active"])
        self.assertTrue(read["read_at"])
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(url).json()["unread_count"],2)
        self.client.force_login(self.seller)
        visible.resolved_at=timezone.now()
        visible.save(update_fields=["resolved_at"])
        newer=StockAlertEpisode.objects.create(balance=visible.balance,kind="out")
        self.assertEqual(self.client.get(url).json()["stock"]["items"][0]["id"],newer.pk)
        self.assertFalse(self.client.get(url+"?view=read").json()["stock"]["items"][0]["active"])
        # Revoking the warehouse or permission hides read history too.
        self.profile.warehouses.clear()
        self.assertEqual(self.client.get(url+"?view=read").json()["stock"]["count"],0)
        self.post(mark,{"source":"stock","id":visible.pk},status=404)

    def test_cash_overdue_and_difference_are_distinct_notifications(self):
        owner_cash=self.open_cash()
        self.client.force_login(self.seller)
        seller_cash=self.open_cash()
        CashSession.objects.filter(pk__in=[owner_cash,seller_cash]).update(business_date=timezone.localdate()-timedelta(days=1))
        url="/api/notifications/"
        mark=url+"read/"
        self.post(mark,{"source":"cash_overdue","id":owner_cash},status=404)
        self.post(mark,{"source":"cash_overdue","id":seller_cash},status=200)
        self.assertEqual(self.client.get(url).json()["cash"]["count"],0)
        self.assertEqual(CashSession.objects.get(pk=seller_cash).status,"open")
        CashSession.objects.filter(pk=seller_cash).update(status="closed",closed_at=timezone.now(),closed_by=self.seller,counted_amount=100,expected_at_close=0,difference=100)
        current=self.client.get(url).json()["cash"]["items"][0]
        self.assertEqual(current["source"],"cash_difference")
        self.assertIsNone(current["read_at"])
        self.assertFalse(self.client.get(url+"?view=read").json()["cash"]["items"][0]["active"])
        self.post(mark,{"source":"cash_difference","id":seller_cash},status=200)
        self.assertIsNone(CashSession.objects.get(pk=seller_cash).difference_checked_at)
        history=self.client.get(url+"?view=read").json()["cash"]
        self.assertEqual(history["count"],2)
        self.assertEqual({i["source"] for i in history["items"]},{"cash_overdue","cash_difference"})
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(url).json()["cash"]["count"],2)

    def test_mark_all_covers_all_pages_only_within_permissions(self):
        for i in range(12):
            p=Product.objects.create(name=f"Notification produit {i}",reference=f"NOTIF{i}",unit=self.product.unit,category=self.product.category)
            b=StockBalance.objects.create(warehouse=self.main,product=p,quantity=0)
            StockAlertEpisode.objects.create(balance=b,kind="out")
        StockAlertEpisode.objects.create(balance=StockBalance.objects.get(warehouse=self.other,product=self.product),kind="out")
        self.client.force_login(self.seller)
        cash=self.open_cash()
        CashSession.objects.filter(pk=cash).update(business_date=timezone.localdate()-timedelta(days=1))
        url="/api/notifications/"
        mark=url+"read/"
        first=self.client.get(url).json()["stock"]
        self.assertEqual(first["count"],12)
        self.assertEqual(len(first["items"]),10)
        self.assertEqual(first["pages"],2)
        self.assertEqual(len(self.client.get(url+"?stock_page=999").json()["stock"]["items"]),2)
        self.post(mark,{"all":True},status=200)
        self.post(mark,{"all":True},status=200)
        self.assertEqual(self.client.get(url).json()["unread_count"],0)
        history=self.client.get(url+"?view=read&stock_page=2").json()
        self.assertEqual(history["read_count"],13)
        self.assertEqual(len(history["stock"]["items"]),2)
        self.assertEqual(history["stock"]["count"],12)
        self.assertEqual(history["cash"]["count"],1)
        self.assertEqual(StockAlertEpisode.objects.filter(resolved_at=None).count(),13)
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(url).json()["unread_count"],14)

    def test_notification_mark_requires_permission_csrf_and_strict_input(self):
        from django.test import Client
        from .models import NotificationRead
        url="/api/notifications/"
        mark=url+"read/"
        for invalid in ({"all":1},{"all":True,"id":1},{"source":"other","id":1},{"source":"stock","id":True},{"source":"stock","id":2**63}):
            self.post(mark,invalid,status=400)
        self.assertEqual(self.client.get(url+"?view=invalid").status_code,400)
        csrf_client=Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.owner)
        self.assertEqual(csrf_client.post(mark,{"all":True},content_type="application/json").status_code,403)
        self.client.force_login(self.seller)
        self.profile.permissions=["clients.view"]
        self.profile.save()
        self.post(mark,{"all":True},status=403)
        self.client.logout()
        self.post(mark,{"all":True},status=403)
        self.assertFalse(NotificationRead.objects.exists())
