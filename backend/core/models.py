from django.conf import settings
from django.db import models

class Branding(models.Model):
    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    app_name = models.CharField(max_length=60, default="EMOSTOCK")
    company_name = models.CharField(max_length=120, default="")
    phone = models.CharField(max_length=30, blank=True)
    address = models.CharField(max_length=240, blank=True)
    logo_data = models.BinaryField(blank=True, default=bytes)
    document_header = models.BinaryField(blank=True, default=bytes)
    document_format = models.CharField(max_length=2, choices=[("A4","A4"),("A5","A5")], default="A4")
    document_font = models.CharField(max_length=12, choices=[("standard","Standard"),("large","Grande")], default="standard")
    document_footer = models.CharField(max_length=360, blank=True, default="")
    company_tax_id = models.CharField(max_length=80, blank=True, default="")
    company_registration = models.CharField(max_length=80, blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)
    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(id=1), name="branding_singleton")]

class LoginAppearance(models.Model):
    """Public login background, isolated from business branding queries."""
    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    image_data = models.BinaryField()
    content_hash = models.CharField(max_length=64)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(id=1), name="login_appearance_singleton")]

class AccountAvatar(models.Model):
    """Private, optimized avatar for one authenticated user."""
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="account_avatar")
    image_data = models.BinaryField()
    content_hash = models.CharField(max_length=64)


class OwnerContact(models.Model):
    # Owner's personal contact is separate from company branding and employee phone.
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="owner_contact")
    phone = models.CharField(max_length=30, blank=True, default="")

class OwnerSecurity(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    secret_encrypted = models.TextField()
    last_step = models.BigIntegerField(default=-1)
    recovery_hashes = models.JSONField(default=list)

class LoginRate(models.Model):
    key = models.CharField(max_length=64, primary_key=True)
    window_start = models.DateTimeField()
    attempts = models.PositiveIntegerField(default=0)

class AuditEvent(models.Model):
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    action = models.CharField(max_length=60)
    subject = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="subject_audit_events")
    details = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        ordering = ["-created_at"]

class EmployeeProfile(models.Model):
    class Role(models.TextChoices):
        ADMIN = "admin", "Administrateur"
        SELLER = "seller", "Vendeur"
        WAREHOUSE = "warehouse", "Magasinier"

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="employee")
    role = models.CharField(max_length=16, choices=Role.choices)
    phone = models.CharField(max_length=30, blank=True)
    permissions = models.JSONField(default=list)
    all_warehouses = models.BooleanField(default=True)
    warehouses = models.ManyToManyField("Warehouse", blank=True)
    must_change_password = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

class Category(models.Model):
    name = models.CharField(max_length=100)
    active = models.BooleanField(default=True)
    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(models.functions.Lower("name"), name="catalog_category_name_ci")]

class Unit(models.Model):
    code = models.CharField(max_length=15, unique=True)
    name = models.CharField(max_length=80)
    allows_decimal = models.BooleanField(default=False)
    active = models.BooleanField(default=True)
    class Meta:
        ordering = ["code"]

class Product(models.Model):
    reference = models.CharField(max_length=80, unique=True)
    name = models.CharField(max_length=180)
    category = models.ForeignKey(Category, on_delete=models.PROTECT)
    unit = models.ForeignKey(Unit, on_delete=models.PROTECT)
    description = models.CharField(max_length=500, blank=True)
    purchase_price = models.DecimalField(max_digits=14, decimal_places=0, null=True, blank=True)
    sale_price = models.DecimalField(max_digits=14, decimal_places=0, null=True, blank=True)
    low_stock_threshold = models.DecimalField(max_digits=18, decimal_places=6, default=0)
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    class Meta:
        ordering = ["name","id"]
        constraints = [
            models.UniqueConstraint(models.functions.Lower("name"), name="catalog_product_name_ci"),
            models.CheckConstraint(condition=models.Q(purchase_price__gte=0)|models.Q(purchase_price__isnull=True),name="catalog_product_purchase_nonnegative"),
            models.CheckConstraint(condition=models.Q(sale_price__gte=0)|models.Q(sale_price__isnull=True),name="catalog_product_sale_nonnegative"),
            models.CheckConstraint(condition=models.Q(low_stock_threshold__gte=0),name="catalog_product_threshold_nonnegative"),
        ]

class Packaging(models.Model):
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="packagings")
    name = models.CharField(max_length=60)
    factor = models.DecimalField(max_digits=18, decimal_places=6)
    purchase_price = models.DecimalField(max_digits=14, decimal_places=0, null=True, blank=True)
    sale_price = models.DecimalField(max_digits=14, decimal_places=0, null=True, blank=True)
    active = models.BooleanField(default=True)
    class Meta:
        ordering = ["-factor","id"]
        constraints = [
            models.UniqueConstraint(models.functions.Lower("name"), models.F("product"), condition=models.Q(active=True), name="catalog_packaging_active_name_ci"),
            models.CheckConstraint(condition=models.Q(factor__gt=0),name="catalog_packaging_factor_positive"),
            models.CheckConstraint(condition=models.Q(purchase_price__gte=0)|models.Q(purchase_price__isnull=True),name="catalog_packaging_purchase_nonnegative"),
            models.CheckConstraint(condition=models.Q(sale_price__gte=0)|models.Q(sale_price__isnull=True),name="catalog_packaging_sale_nonnegative"),
        ]

class CatalogBarcode(models.Model):
    code = models.CharField(max_length=80, unique=True)
    product = models.OneToOneField(Product, null=True, blank=True, on_delete=models.CASCADE, related_name="barcode_record")
    packaging = models.OneToOneField(Packaging, null=True, blank=True, on_delete=models.CASCADE, related_name="barcode_record")
    class Meta:
        constraints = [models.CheckConstraint(condition=(models.Q(product__isnull=False, packaging__isnull=True)|models.Q(product__isnull=True,packaging__isnull=False)),name="catalog_barcode_exactly_one_target")]

class Warehouse(models.Model):
    name = models.CharField(max_length=100)
    address = models.CharField(max_length=240, blank=True)
    active = models.BooleanField(default=True)
    class Meta:
        ordering = ["name", "id"]
        constraints = [models.UniqueConstraint(models.functions.Lower("name"), name="warehouse_name_ci")]

class StockBalance(models.Model):
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="balances")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="stock_balances")
    quantity = models.DecimalField(max_digits=18, decimal_places=6, default=0)
    threshold = models.DecimalField(max_digits=18, decimal_places=6, null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)
    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["warehouse","product"], name="stock_balance_unique"),
            models.CheckConstraint(condition=models.Q(quantity__gte=0), name="stock_qty_nonnegative"),
            models.CheckConstraint(condition=models.Q(threshold__gte=0)|models.Q(threshold__isnull=True), name="stock_threshold_nonnegative"),
        ]

class StockDocument(models.Model):
    class Kind(models.TextChoices):
        ENTRY = "entry", "Entrée"
        EXIT = "exit", "Sortie"
        TRANSFER = "transfer", "Transfert"
        INVENTORY = "inventory", "Inventaire"
    class Status(models.TextChoices):
        PENDING = "pending", "À valider"
        VALIDATED = "validated", "Validé"
        REJECTED = "rejected", "Rejeté"
    request_key = models.UUIDField(unique=True)
    reference = models.CharField(max_length=40, unique=True)
    legacy_reference = models.CharField(max_length=40, blank=True, default="")
    kind = models.CharField(max_length=12, choices=Kind.choices)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="stock_documents")
    destination = models.ForeignKey(Warehouse, on_delete=models.PROTECT, null=True, blank=True, related_name="incoming_documents")
    note = models.CharField(max_length=500)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="stock_created")
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, related_name="stock_reviewed")
    created_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True)
    rejection_reason = models.CharField(max_length=500, blank=True)
    class Meta:
        ordering = ["-created_at","-id"]
        constraints = [models.CheckConstraint(condition=(models.Q(kind="transfer",destination__isnull=False)&~models.Q(warehouse=models.F("destination")))|(~models.Q(kind="transfer")&models.Q(destination__isnull=True)),name="stock_doc_destination_valid")]

class StockDocumentLine(models.Model):
    document = models.ForeignKey(StockDocument, on_delete=models.PROTECT, related_name="lines")
    product = models.ForeignKey(Product, on_delete=models.PROTECT)
    entered_quantity = models.DecimalField(max_digits=18, decimal_places=6)
    unit_label = models.CharField(max_length=60)
    factor = models.DecimalField(max_digits=18, decimal_places=6)
    base_quantity = models.DecimalField(max_digits=18, decimal_places=6)
    base_unit = models.CharField(max_length=15)
    theoretical = models.DecimalField(max_digits=18, decimal_places=6, null=True)
    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["document","product"],name="stock_line_product_unique"),
            models.CheckConstraint(condition=models.Q(base_quantity__gte=0,entered_quantity__gte=0,factor__gt=0),name="stock_line_qty_valid"),
        ]

class StockLedger(models.Model):
    line = models.ForeignKey(StockDocumentLine, on_delete=models.PROTECT, related_name="ledger")
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT)
    before = models.DecimalField(max_digits=18, decimal_places=6)
    delta = models.DecimalField(max_digits=18, decimal_places=6)
    after = models.DecimalField(max_digits=18, decimal_places=6)
    class Meta:
        constraints = [models.UniqueConstraint(fields=["line","warehouse"],name="stock_ledger_unique"),models.CheckConstraint(condition=models.Q(before__gte=0,after__gte=0),name="stock_ledger_nonnegative")]

class StockAlertEpisode(models.Model):
    balance = models.ForeignKey(StockBalance, on_delete=models.PROTECT, related_name="alerts")
    kind = models.CharField(max_length=10, choices=[("low","Stock faible"),("out","Rupture")])
    opened_at = models.DateTimeField(auto_now_add=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    class Meta:
        ordering = ["-opened_at","-id"]
        constraints = [models.UniqueConstraint(fields=["balance"],condition=models.Q(resolved_at__isnull=True),name="stock_alert_active_unique")]

class Supplier(models.Model):
    name = models.CharField(max_length=150)
    phone = models.CharField(max_length=30, blank=True)
    address = models.CharField(max_length=240, blank=True)
    email = models.EmailField(max_length=254, blank=True)
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        ordering = ["name","id"]
        constraints = [models.UniqueConstraint(models.functions.Lower("name"), name="supplier_name_ci")]

class PurchaseDocument(models.Model):
    class Kind(models.TextChoices):
        ORDER = "order", "Bon de commande"
        RECEIPT = "receipt", "Achat / réception"
    class Status(models.TextChoices):
        ORDERED = "ordered", "Commandé"
        PARTIAL = "partial", "Réception partielle"
        RECEIVED = "received", "Réception complète"
        CANCELLED = "cancelled", "Annulé / clôturé"
        PENDING = "pending", "À valider"
        VALIDATED = "validated", "Validé"
        REJECTED = "rejected", "Rejeté"
    request_key = models.UUIDField(unique=True)
    reference = models.CharField(max_length=40, unique=True)
    kind = models.CharField(max_length=12, choices=Kind.choices)
    status = models.CharField(max_length=12, choices=Status.choices)
    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, related_name="documents")
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT)
    order = models.ForeignKey("self", on_delete=models.PROTECT, null=True, blank=True, related_name="receipts")
    stock_document = models.OneToOneField(StockDocument, on_delete=models.PROTECT, null=True, blank=True, related_name="purchase")
    supplier_reference = models.CharField(max_length=80, blank=True)
    note = models.CharField(max_length=500, blank=True)
    rejection_reason = models.CharField(max_length=500, blank=True)
    total = models.DecimalField(max_digits=14, decimal_places=0, default=0)
    paid = models.DecimalField(max_digits=14, decimal_places=0, default=0)
    initial_payment_mode = models.CharField(max_length=10, choices=[("credit","Crédit"),("full","Tout"),("half","Moitié"),("custom","Autre")], default="credit")
    initial_payment_amount = models.DecimalField(max_digits=14, decimal_places=0, default=0)
    initial_payment_method = models.CharField(max_length=12, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="purchase_created")
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, related_name="purchase_reviewed")
    created_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True)
    class Meta:
        ordering = ["-created_at","-id"]
        constraints = [
            models.CheckConstraint(condition=models.Q(total__gte=0,paid__gte=0,paid__lte=models.F("total")),name="purchase_amount_valid"),
            models.CheckConstraint(condition=models.Q(initial_payment_amount__gte=0,initial_payment_amount__lte=models.F("total")),name="purchase_initial_amount_valid"),
            models.CheckConstraint(condition=models.Q(kind="receipt")|models.Q(initial_payment_amount=0,initial_payment_mode="credit"),name="purchase_order_initial_payment_zero"),
            models.CheckConstraint(condition=models.Q(kind="order",order__isnull=True,status__in=["ordered","partial","received","cancelled"],paid=0,stock_document__isnull=True)|models.Q(kind="receipt",status__in=["pending","validated","rejected"]),name="purchase_document_kind_valid"),
            models.CheckConstraint(condition=models.Q(status="validated",stock_document__isnull=False)|(~models.Q(status="validated")&models.Q(stock_document__isnull=True,paid=0)),name="purchase_stock_link_valid"),
        ]

class PurchaseLine(models.Model):
    document = models.ForeignKey(PurchaseDocument, on_delete=models.PROTECT, related_name="lines")
    order_line = models.ForeignKey("self", on_delete=models.PROTECT, null=True, blank=True, related_name="received_lines")
    product = models.ForeignKey(Product, on_delete=models.PROTECT)
    designation = models.CharField(max_length=180)
    product_reference = models.CharField(max_length=80)
    quantity = models.DecimalField(max_digits=18, decimal_places=6)
    unit_label = models.CharField(max_length=60)
    factor = models.DecimalField(max_digits=18, decimal_places=6)
    base_quantity = models.DecimalField(max_digits=18, decimal_places=6)
    base_unit = models.CharField(max_length=15)
    unit_price = models.DecimalField(max_digits=14, decimal_places=0)
    line_total = models.DecimalField(max_digits=14, decimal_places=0)
    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["document","product"],name="purchase_line_product_unique"),
            models.CheckConstraint(condition=models.Q(quantity__gt=0,factor__gt=0,base_quantity__gt=0,unit_price__gte=0,line_total__gte=0),name="purchase_line_amount_valid"),
        ]

class SupplierPayment(models.Model):
    class Method(models.TextChoices):
        CASH = "cash", "Espèces"
        MOBILE = "mobile", "Mobile Money"
        BANK = "bank", "Virement"
        CHEQUE = "cheque", "Chèque"
        OTHER = "other", "Autre"
    document = models.ForeignKey(PurchaseDocument, on_delete=models.PROTECT, related_name="payments")
    request_key = models.UUIDField(unique=True)
    reference = models.CharField(max_length=40, unique=True)
    amount = models.DecimalField(max_digits=14, decimal_places=0)
    method = models.CharField(max_length=12, choices=Method.choices)
    note = models.CharField(max_length=240, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        ordering = ["-created_at","-id"]
        constraints = [models.CheckConstraint(condition=models.Q(amount__gt=0),name="supplier_payment_positive")]

class CashSession(models.Model):
    class Status(models.TextChoices):
        OPEN = "open", "Ouverte"
        CLOSED = "closed", "Clôturée"
    request_key = models.UUIDField(unique=True)
    reference = models.CharField(max_length=40, unique=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="cash_sessions")
    business_date = models.DateField()
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.OPEN)
    opening_amount = models.DecimalField(max_digits=14, decimal_places=0)
    opening_note = models.CharField(max_length=240, blank=True)
    opened_at = models.DateTimeField(auto_now_add=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    closed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, related_name="cash_sessions_closed")
    counted_amount = models.DecimalField(max_digits=14, decimal_places=0, null=True)
    expected_at_close = models.DecimalField(max_digits=14, decimal_places=0, null=True)
    difference = models.DecimalField(max_digits=14, decimal_places=0, null=True)
    closing_note = models.CharField(max_length=500, blank=True)
    difference_checked_at = models.DateTimeField(null=True, blank=True)
    difference_checked_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, related_name="cash_differences_checked")
    class Meta:
        ordering = ["-business_date","-id"]
        constraints = [
            models.UniqueConstraint(fields=["user","business_date"],name="cash_session_user_day_unique"),
            models.UniqueConstraint(fields=["user"],condition=models.Q(status="open"),name="cash_single_open_per_user"),
            models.CheckConstraint(condition=models.Q(opening_amount__gte=0),name="cash_opening_positive"),
            models.CheckConstraint(condition=models.Q(status="open",closed_at__isnull=True,closed_by__isnull=True,counted_amount__isnull=True,expected_at_close__isnull=True,difference__isnull=True)|models.Q(status="closed",closed_at__isnull=False,closed_by__isnull=False,counted_amount__gte=0,expected_at_close__gte=0,difference__isnull=False),name="cash_session_close_fields"),
        ]

class NotificationRead(models.Model):
    """A personal reading receipt, separate from the business alert's resolution."""
    class Source(models.TextChoices):
        STOCK = "stock", "Stock"
        CASH_OVERDUE = "cash_overdue", "Caisse non clôturée"
        CASH_DIFFERENCE = "cash_difference", "Écart de caisse"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notification_reads")
    source = models.CharField(max_length=20, choices=Source.choices)
    stock_alert = models.ForeignKey(StockAlertEpisode, null=True, blank=True, on_delete=models.CASCADE)
    cash_session = models.ForeignKey(CashSession, null=True, blank=True, on_delete=models.CASCADE)
    read_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-read_at", "-id"]
        constraints = [
            models.CheckConstraint(condition=(
                models.Q(source="stock", stock_alert__isnull=False, cash_session__isnull=True)
                | models.Q(source__in=["cash_overdue","cash_difference"], stock_alert__isnull=True, cash_session__isnull=False)
            ), name="notification_read_source_valid"),
            models.UniqueConstraint(fields=["user","stock_alert"], condition=models.Q(stock_alert__isnull=False), name="notification_read_stock_unique"),
            models.UniqueConstraint(fields=["user","cash_session","source"], condition=models.Q(cash_session__isnull=False), name="notification_read_cash_unique"),
        ]
        indexes = [models.Index(fields=["user","-read_at"], name="notification_reads_user_date")]


class CashMovement(models.Model):
    class Kind(models.TextChoices):
        DEPOSIT = "deposit", "Apport de caisse"
        WITHDRAWAL = "withdrawal", "Retrait de caisse"
        EXPENSE = "expense", "Dépense"
        SUPPLIER_PAYMENT = "supplier_payment", "Règlement fournisseur"
        SALE_PAYMENT = "sale_payment", "Encaissement vente"
        DEBT_PAYMENT = "debt_payment", "Règlement dette client"
        SALE_REFUND = "sale_refund", "Remboursement client"
    class Direction(models.TextChoices):
        IN = "in", "Entrée"
        OUT = "out", "Sortie"
    request_key = models.UUIDField(unique=True)
    reference = models.CharField(max_length=40, unique=True)
    session = models.ForeignKey(CashSession, on_delete=models.PROTECT, related_name="movements")
    kind = models.CharField(max_length=20, choices=Kind.choices)
    direction = models.CharField(max_length=3, choices=Direction.choices)
    method = models.CharField(max_length=12, choices=SupplierPayment.Method.choices)
    amount = models.DecimalField(max_digits=14, decimal_places=0)
    note = models.CharField(max_length=500)
    supplier_payment = models.OneToOneField(SupplierPayment, on_delete=models.PROTECT, null=True, blank=True, related_name="cash_movement")
    sale_payment = models.OneToOneField("SalePayment", on_delete=models.PROTECT, null=True, blank=True, related_name="cash_movement")
    sale_return = models.OneToOneField("SaleReturn", on_delete=models.PROTECT, null=True, blank=True, related_name="cash_movement")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="cash_movements")
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        ordering = ["-created_at","-id"]
        constraints = [
            models.CheckConstraint(condition=models.Q(amount__gt=0),name="cash_movement_amount_positive"),
            models.CheckConstraint(condition=(models.Q(sale_return__isnull=True)&(models.Q(kind="deposit",direction="in",method="cash",supplier_payment__isnull=True,sale_payment__isnull=True)|models.Q(kind="withdrawal",direction="out",method="cash",supplier_payment__isnull=True,sale_payment__isnull=True)|models.Q(kind="expense",direction="out",supplier_payment__isnull=True,sale_payment__isnull=True)|models.Q(kind="supplier_payment",direction="out",supplier_payment__isnull=False,sale_payment__isnull=True)|models.Q(kind__in=["sale_payment","debt_payment"],direction="in",supplier_payment__isnull=True,sale_payment__isnull=False)))|models.Q(kind="sale_refund",direction="out",supplier_payment__isnull=True,sale_payment__isnull=True,sale_return__isnull=False),name="cash_movement_kind_valid"),
        ]

class Customer(models.Model):
    reference = models.CharField(max_length=40, unique=True)
    name = models.CharField(max_length=150)
    phone = models.CharField(max_length=30, blank=True)
    address = models.CharField(max_length=240, blank=True)
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        ordering = ["name","id"]
        indexes = [models.Index(fields=["name"]),models.Index(fields=["phone"])]

class Sale(models.Model):
    request_key = models.UUIDField(unique=True)
    reference = models.CharField(max_length=40, unique=True)
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, null=True, blank=True, related_name="sales")
    customer_name = models.CharField(max_length=150, default="Client comptoir")
    customer_phone = models.CharField(max_length=30, blank=True)
    customer_address = models.CharField(max_length=240, blank=True)
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT)
    stock_document = models.OneToOneField(StockDocument, on_delete=models.PROTECT, related_name="sale")
    session = models.ForeignKey(CashSession, on_delete=models.PROTECT, related_name="sales")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="sales_created")
    subtotal = models.DecimalField(max_digits=14, decimal_places=0)
    discount = models.DecimalField(max_digits=14, decimal_places=0, default=0)
    total = models.DecimalField(max_digits=14, decimal_places=0)
    paid = models.DecimalField(max_digits=14, decimal_places=0, default=0)
    returned_amount = models.DecimalField(max_digits=14, decimal_places=0, default=0)
    refunded_amount = models.DecimalField(max_digits=14, decimal_places=0, default=0)
    return_state = models.CharField(max_length=10, choices=[("none","Aucun retour"),("partial","Retour partiel"),("full","Retour complet")], default="none")
    @property
    def net_total(self):return self.total-self.returned_amount
    @property
    def net_paid(self):return self.paid-self.refunded_amount
    @property
    def balance(self):return self.net_total-self.net_paid
    note = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        ordering = ["-created_at","-id"]
        constraints = [
            models.CheckConstraint(condition=models.Q(subtotal__gte=0,discount__gte=0,total__gte=0,paid__gte=0,paid__lte=models.F("total"),total=models.F("subtotal")-models.F("discount")),name="sale_amount_valid"),
            models.CheckConstraint(condition=models.Q(customer__isnull=False)|models.Q(paid=models.F("total")),name="sale_anonymous_no_credit"),
            models.CheckConstraint(condition=models.Q(returned_amount__gte=0,returned_amount__lte=models.F("total"),refunded_amount__gte=0,refunded_amount__lte=models.F("paid")) & models.Q(refunded_amount__lte=models.F("returned_amount")) & models.Q(paid__lte=models.F("total")-models.F("returned_amount")+models.F("refunded_amount")),name="sale_net_amount_valid"),
        ]

class SaleLine(models.Model):
    sale = models.ForeignKey(Sale, on_delete=models.PROTECT, related_name="lines")
    product = models.ForeignKey(Product, on_delete=models.PROTECT)
    designation = models.CharField(max_length=180)
    product_reference = models.CharField(max_length=80)
    quantity = models.DecimalField(max_digits=18, decimal_places=6)
    unit_label = models.CharField(max_length=60)
    factor = models.DecimalField(max_digits=18, decimal_places=6)
    base_quantity = models.DecimalField(max_digits=18, decimal_places=6)
    base_unit = models.CharField(max_length=15)
    unit_price = models.DecimalField(max_digits=14, decimal_places=0)
    line_total = models.DecimalField(max_digits=14, decimal_places=0)
    cost_total = models.DecimalField(max_digits=32, decimal_places=0, null=True, blank=True)
    invoice_quantity = models.DecimalField(max_digits=18, decimal_places=6)
    invoice_unit = models.CharField(max_length=60)
    invoice_unit_price = models.DecimalField(max_digits=14, decimal_places=0)
    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(quantity__gt=0,factor__gt=0,base_quantity__gt=0,unit_price__gte=0,line_total__gte=0,invoice_quantity__gt=0,invoice_unit_price__gte=0),name="sale_line_valid")]

class SalePayment(models.Model):
    sale = models.ForeignKey(Sale, on_delete=models.PROTECT, related_name="payments")
    request_key = models.UUIDField(unique=True)
    reference = models.CharField(max_length=40, unique=True)
    amount = models.DecimalField(max_digits=14, decimal_places=0)
    method = models.CharField(max_length=12, choices=SupplierPayment.Method.choices)
    balance_before = models.DecimalField(max_digits=14, decimal_places=0, null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        ordering = ["-created_at","-id"]
        constraints = [models.CheckConstraint(condition=models.Q(amount__gt=0),name="sale_payment_positive")]

class SaleReturn(models.Model):
    class Kind(models.TextChoices):
        PARTIAL="partial","Partiel"
        FULL="full","Complet"
    sale = models.ForeignKey(Sale, on_delete=models.PROTECT, related_name="returns")
    request_key = models.UUIDField(unique=True)
    reference = models.CharField(max_length=40,unique=True)
    kind = models.CharField(max_length=10,choices=Kind.choices)
    total = models.DecimalField(max_digits=14,decimal_places=0)
    debt_reduction = models.DecimalField(max_digits=14,decimal_places=0)
    refund = models.DecimalField(max_digits=14,decimal_places=0)
    balance_before = models.DecimalField(max_digits=14,decimal_places=0)
    balance_after = models.DecimalField(max_digits=14,decimal_places=0)
    refund_method = models.CharField(max_length=12,choices=SupplierPayment.Method.choices,blank=True)
    stock_document = models.OneToOneField(StockDocument,on_delete=models.PROTECT,null=True,blank=True,related_name="sale_return")
    note = models.CharField(max_length=500)
    payload_hash = models.CharField(max_length=64)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name="sale_returns")
    created_at = models.DateTimeField(auto_now_add=True)
    class Meta:
        ordering=["-created_at","-id"]
        constraints=[
            models.CheckConstraint(condition=models.Q(total__gte=0,debt_reduction__gte=0,refund__gte=0,balance_before__gte=0,balance_after__gte=0,total=models.F("debt_reduction")+models.F("refund"),balance_after=models.F("balance_before")-models.F("debt_reduction")),name="sale_return_amount_valid"),
            models.CheckConstraint(condition=models.Q(refund=0,refund_method="")|models.Q(refund__gt=0,refund_method__in=["cash","mobile","bank","cheque","other"]),name="sale_return_method_valid"),
        ]

class SaleReturnLine(models.Model):
    class Condition(models.TextChoices):
        GOOD="good","Bon état"
        DAMAGED="damaged","Défectueux"
    document=models.ForeignKey(SaleReturn,on_delete=models.PROTECT,related_name="lines")
    sale_line=models.ForeignKey(SaleLine,on_delete=models.PROTECT,related_name="returned_lines")
    condition=models.CharField(max_length=10,choices=Condition.choices)
    quantity=models.DecimalField(max_digits=18,decimal_places=6)
    amount=models.DecimalField(max_digits=14,decimal_places=0)
    restock_cost=models.DecimalField(max_digits=32,decimal_places=0,null=True,blank=True)
    class Meta:
        constraints=[
            models.UniqueConstraint(fields=["document","sale_line","condition"],name="sale_return_line_unique"),
            models.CheckConstraint(condition=models.Q(quantity__gt=0,amount__gte=0,condition__in=["good","damaged"]),name="sale_return_line_valid"),
        ]

class Quote(models.Model):
    class Status(models.TextChoices):
        OPEN = "open", "En cours"
        CONVERTED = "converted", "Convertie"
        CANCELLED = "cancelled", "Annulée"
    request_key = models.UUIDField(unique=True)
    reference = models.CharField(max_length=40, unique=True)
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="quotes")
    customer_name = models.CharField(max_length=150)
    customer_phone = models.CharField(max_length=30, blank=True)
    customer_address = models.CharField(max_length=240, blank=True)
    warehouse = models.ForeignKey(Warehouse,on_delete=models.PROTECT)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name="quotes_created")
    subtotal = models.DecimalField(max_digits=14,decimal_places=0)
    discount = models.DecimalField(max_digits=14,decimal_places=0,default=0)
    total = models.DecimalField(max_digits=14,decimal_places=0)
    note = models.CharField(max_length=500,blank=True)
    status = models.CharField(max_length=12,choices=Status.choices,default=Status.OPEN)
    # Legacy P08 date retained for compatibility; quotes no longer expire.
    valid_until = models.DateField(null=True,blank=True)
    version = models.PositiveIntegerField(default=1)
    converted_sale = models.OneToOneField(Sale,on_delete=models.PROTECT,null=True,blank=True,related_name="source_quote")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    class Meta:
        ordering = ["-created_at","-id"]
        constraints = [
            models.CheckConstraint(condition=models.Q(subtotal__gte=0,discount__gte=0,total__gte=0,total=models.F("subtotal")-models.F("discount")),name="quote_amount_valid"),
            models.CheckConstraint(condition=(models.Q(status="converted",converted_sale__isnull=False)|models.Q(status__in=["open","cancelled"],converted_sale__isnull=True)),name="quote_status_valid"),
        ]

class QuoteLine(models.Model):
    quote = models.ForeignKey(Quote,on_delete=models.PROTECT,related_name="lines")
    product = models.ForeignKey(Product,on_delete=models.PROTECT)
    packaging = models.ForeignKey(Packaging,on_delete=models.PROTECT,null=True,blank=True)
    designation = models.CharField(max_length=180)
    product_reference = models.CharField(max_length=80)
    quantity = models.DecimalField(max_digits=18,decimal_places=6)
    unit_label = models.CharField(max_length=60)
    factor = models.DecimalField(max_digits=18,decimal_places=6)
    base_quantity = models.DecimalField(max_digits=18,decimal_places=6)
    base_unit = models.CharField(max_length=15)
    unit_price = models.DecimalField(max_digits=14,decimal_places=0)
    line_total = models.DecimalField(max_digits=14,decimal_places=0)
    invoice_quantity = models.DecimalField(max_digits=18,decimal_places=6)
    invoice_unit = models.CharField(max_length=60)
    invoice_unit_price = models.DecimalField(max_digits=14,decimal_places=0)
    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(quantity__gt=0,factor__gt=0,base_quantity__gt=0,unit_price__gte=0,line_total__gte=0,invoice_quantity__gt=0,invoice_unit_price__gte=0),name="quote_line_valid")]
