"""Concurrent mutations: use actual PostgreSQL row locks, not SQLite."""
import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless
from django.contrib.auth import get_user_model
from django.db import connection, connections, close_old_connections
from django.test import Client, TransactionTestCase, override_settings
from .models import Warehouse, Unit, Category, Product, StockBalance, Sale, SalePayment, StockLedger, CashMovement, EmployeeProfile, StockAlertEpisode, NotificationRead
from .permissions import ROLE_DEFAULTS


@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL row locks")
@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class ConcurrentMutationTests(TransactionTestCase):
    def setUp(self):
        self.w, _ = Warehouse.objects.get_or_create(name="Dépôt principal")
        unit, _ = Unit.objects.get_or_create(code="PCS", defaults={"name":"Pièce"})
        cat, _ = Category.objects.get_or_create(name="Général")
        self.p = Product.objects.create(name="Article", reference="RACE", unit=unit, category=cat, sale_price=600)
        self.stock = StockBalance.objects.create(warehouse=self.w,product=self.p,quantity=1)
        self.owner = get_user_model().objects.create_superuser("race-owner",password="Test-1234!")
        self.sellers = []
        for i in range(2):
            user = get_user_model().objects.create_user(f"race-{i}",password="Test-1234!")
            profile = EmployeeProfile.objects.create(user=user,role="seller",permissions=ROLE_DEFAULTS["seller"],all_warehouses=False,must_change_password=False)
            profile.warehouses.add(self.w)
            self.sellers.append(user)
        for user in [self.owner,*self.sellers]:
            c = Client()
            c.force_login(user)
            r = c.post("/api/cash/open/",{"request_key":str(uuid.uuid4()),"opening_amount":"0"},content_type="application/json")
            self.assertEqual(r.status_code,201,r.content)

    def payload(self, **kwargs):
        return {"request_key":str(uuid.uuid4()),"warehouse_id":self.w.pk,"lines":[{"product_id":self.p.pk,"quantity":"1","unit_price":"600"}],"payment_mode":"full","payment_method":"cash",**kwargs}

    def race(self, path, payload):
        barrier = Barrier(2)
        def worker(user):
            close_old_connections()
            try:
                client=Client()
                client.force_login(user)
                barrier.wait(timeout=10)
                r=client.post(path,payload(),content_type="application/json")
                return r.status_code, r.content
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(worker,self.sellers))
        self.assertEqual(sorted(r[0] for r in results),[201,400],results)

    def test_last_stock_unit_cannot_be_sold_twice(self):
        self.race("/api/sales/documents/",self.payload)
        self.stock.refresh_from_db()
        self.assertEqual(self.stock.quantity,0)
        self.assertEqual(Sale.objects.count(),1)
        self.assertEqual(SalePayment.objects.count(),1)
        self.assertEqual(StockLedger.objects.count(),1)
        self.assertEqual(CashMovement.objects.count(),1)

    def test_same_invoice_cannot_be_overpaid(self):
        client=Client()
        client.force_login(self.owner)
        c=client.post("/api/sales/customers/",{"name":"Client"},content_type="application/json")
        self.assertEqual(c.status_code,201,c.content)
        r=client.post("/api/sales/documents/",self.payload(customer_id=c.json()["customer"]["id"],payment_mode="credit"),content_type="application/json")
        self.assertEqual(r.status_code,201,r.content)
        pk=r.json()["sale"]["id"]
        self.race(f"/api/sales/documents/{pk}/payment/",lambda:{"request_key":str(uuid.uuid4()),"amount":"600","method":"cash"})
        self.assertEqual(Sale.objects.get(pk=pk).paid,600)
        self.assertEqual(SalePayment.objects.count(),1)
        self.assertEqual(CashMovement.objects.count(),1)

    def test_same_notification_read_concurrently_once(self):
        alert=StockAlertEpisode.objects.create(balance=self.stock,kind="out")
        barrier=Barrier(2)
        user=self.sellers[0]
        def worker(payload):
            close_old_connections()
            try:
                client=Client()
                client.force_login(user)
                barrier.wait(timeout=10)
                r=client.post("/api/notifications/read/",payload,content_type="application/json")
                return r.status_code,r.content
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(worker,[{"source":"stock","id":alert.pk},{"all":True}]))
        self.assertEqual(sorted(r[0] for r in results),[200,200],results)
        self.assertEqual(NotificationRead.objects.filter(user=user,stock_alert=alert).count(),1)
        alert.refresh_from_db()
        self.assertIsNone(alert.resolved_at)
