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
