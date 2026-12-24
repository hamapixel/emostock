from django.conf import settings
from django.db import models

class Branding(models.Model):
    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    app_name = models.CharField(max_length=60, default="EMOSTOCK")
    company_name = models.CharField(max_length=120, default="")
    phone = models.CharField(max_length=30, blank=True)
    address = models.CharField(max_length=240, blank=True)
    logo_data = models.BinaryField(blank=True, default=bytes)
    updated_at = models.DateTimeField(auto_now=True)
    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(id=1), name="branding_singleton")]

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
    sale_price = models.DecimalField(max_digits=14, decimal_places=0, null=True, blank=True)
    active = models.BooleanField(default=True)
    class Meta:
        ordering = ["-factor","id"]
        constraints = [
            models.UniqueConstraint(models.functions.Lower("name"), models.F("product"), name="catalog_packaging_name_ci"),
            models.CheckConstraint(condition=models.Q(factor__gt=0),name="catalog_packaging_factor_positive"),
            models.CheckConstraint(condition=models.Q(sale_price__gte=0)|models.Q(sale_price__isnull=True),name="catalog_packaging_sale_nonnegative"),
        ]

class CatalogBarcode(models.Model):
    code = models.CharField(max_length=80, unique=True)
    product = models.OneToOneField(Product, null=True, blank=True, on_delete=models.CASCADE, related_name="barcode_record")
    packaging = models.OneToOneField(Packaging, null=True, blank=True, on_delete=models.CASCADE, related_name="barcode_record")
    class Meta:
        constraints = [models.CheckConstraint(condition=(models.Q(product__isnull=False, packaging__isnull=True)|models.Q(product__isnull=True,packaging__isnull=False)),name="catalog_barcode_exactly_one_target")]
