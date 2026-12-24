import hashlib
import base64
from datetime import timedelta
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from cryptography.fernet import Fernet
import pyotp

from .models import LoginRate

def throttle(bucket, value, limit=8, minutes=15):
    key = hashlib.sha256(f"{bucket}:{value}".encode()).hexdigest()
    now = timezone.now()
    with transaction.atomic():
        record, _ = LoginRate.objects.select_for_update().get_or_create(key=key, defaults={"window_start": now})
        if record.window_start <= now - timedelta(minutes=minutes):
            record.window_start, record.attempts = now, 0
        if record.attempts >= limit:
            return False
        record.attempts += 1
        record.save(update_fields=["window_start", "attempts"])
        return True

def cipher():
    key = hashlib.sha256(("emostock:totp:" + settings.SECRET_KEY).encode()).digest()
    return Fernet(base64.urlsafe_b64encode(key))

def matching_step(secret, code, last_step=-1):
    if len(code) != 6 or not code.isascii() or not code.isdigit():
        return None
    current = int(timezone.now().timestamp()) // 30
    totp = pyotp.TOTP(secret)
    import hmac
    for step in (current, current - 1, current + 1):
        if step > last_step and hmac.compare_digest(totp.at(step * 30), code):
            return step
    return None
