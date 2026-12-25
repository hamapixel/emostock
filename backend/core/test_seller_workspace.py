import uuid
from datetime import timedelta
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.utils import timezone
from .models import Category, EmployeeProfile, Product, StockBalance, Unit, Warehouse
from .permissions import ROLE_DEFAULTS


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class SellerWorkspaceTests(TestCase):
    def setUp(self):
        self.owner = get_user_model().objects.create_superuser('owner', password='Password-123!')
        self.client.force_login(self.owner)
        self.w = Warehouse.objects.get(name='Dépôt principal')
        self.p = Product.objects.create(name='Ampoule', reference='L', unit=Unit.objects.get(code='PCS'), category=Category.objects.get(name='Général'), sale_price=600)
        StockBalance.objects.create(warehouse=self.w, product=self.p, quantity=1000)
        self.c = self.post('/api/sales/customers/', {'name': 'Aly', 'phone': '70000000'})['customer']['id']

    def post(self, url, data):
        r = self.client.post(url, data, content_type='application/json')
        self.assertEqual(r.status_code, 201, r.content)
        return r.json()

    def seller(self, username, permissions):
        u = get_user_model().objects.create_user(username, password='Password-123!')
        profile = EmployeeProfile.objects.create(user=u, role='seller', permissions=permissions, all_warehouses=False, must_change_password=False)
        profile.warehouses.add(self.w)
        return u

    def activity(self, user, qty, payment):
        self.client.force_login(user)
        session = self.post('/api/cash/open/', {'request_key': str(uuid.uuid4()), 'opening_amount': '100000'})['session']
        payload = {'warehouse_id': self.w.pk, 'customer_id': self.c, 'lines': [{'product_id': self.p.pk, 'quantity': str(qty), 'unit_price': '600'}]}
        sale = self.post('/api/sales/documents/', {**payload, 'request_key': str(uuid.uuid4()), 'payment_mode': payment, 'payment_method': 'cash'})['sale']
        quote = self.post('/api/quotes/', {**payload, 'request_key': str(uuid.uuid4())})['quote']
        return session, sale, quote

    def test_personal_totals_even_with_global_permissions(self):
        a = self.seller('a', ROLE_DEFAULTS['seller'] + ['sales.view_all', 'cash.view_all', 'reports.view', 'reports.profits', 'prices.purchase.view'])
        b = self.seller('b', ROLE_DEFAULTS['seller'])
        session, sale, quote = self.activity(a, 2, 'half')
        self.activity(b, 10, 'full')
        self.client.force_login(a)
        response = self.client.get('/api/reports/my-workspace/')
        self.assertEqual(response.status_code, 200, response.content)
        data = response.json()
        self.assertEqual((data['sales']['count'], data['sales']['net'], data['sales']['new_credit'], data['sales']['period_due']), (1, '1200', '600', '600'))
        self.assertEqual(data['cash']['net'], '600')
        self.assertEqual(data['cash_session']['id'], session['id'])
        self.assertEqual(data['quotes']['total'], '1200')
        self.assertEqual([r['id'] for r in data['recent_sales']], [sale['id']])
        self.assertEqual([r['id'] for r in data['recent_quotes']], [quote['id']])
        self.assertFalse({'margin', 'profit', 'stock', 'sellers'} & data.keys())
        self.assertEqual(self.client.get(f'/api/reports/my-workspace/?seller={b.pk}').status_code, 400)
        yesterday = (timezone.localdate()-timedelta(days=1)).isoformat()
        past = self.client.get('/api/reports/my-workspace/', {'from': yesterday, 'to': yesterday}).json()
        self.assertEqual(past['sales']['count'], 0)
        self.assertEqual(past['recent_sales'], [])

    def test_permissions_and_authentication(self):
        self.client.logout()
        self.assertEqual(self.client.get('/api/reports/my-workspace/').status_code, 403)
        a = self.seller('limited', ['products.view'])
        self.client.force_login(a)
        result = self.client.get('/api/reports/my-workspace/').json()
        for key in ('sales', 'cash', 'cash_session', 'quotes'):
            self.assertIsNone(result[key])
        self.assertEqual(result['recent_sales'], [])
        self.assertEqual(result['recent_quotes'], [])
        self.assertEqual(self.client.get('/api/bootstrap/').json()['user']['role_code'], 'seller')
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get('/api/bootstrap/').json()['user']['role_code'], 'owner')
