import io
import json
import secrets
import time
import warnings
from PIL import Image, UnidentifiedImageError
import pyotp
from cryptography.fernet import InvalidToken
from django.contrib.auth import authenticate, get_user_model, login, logout
from django.contrib.auth.hashers import check_password, make_password
from django.db import connection, transaction
from django.http import JsonResponse, HttpResponse
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_GET, require_POST
from .models import Branding, OwnerSecurity, AuditEvent
from .security import throttle, cipher, matching_step

def error(message, status=400):
    return JsonResponse({"detail": message}, status=status)

def csrf_failure(request, reason=""):
    return error("Session de sécurité expirée. Actualisez la page.", 403)

def body(request):
    try:
        value = json.loads(request.body)
        return value if isinstance(value, dict) else {}
    except (ValueError, UnicodeDecodeError):
        return {}

def brand():
    return Branding.objects.get_or_create(pk=1)[0]

def brand_data(b, private=False):
    data = {"app_name": b.app_name, "company_name": b.company_name,
        "logo_url": f"/api/logo/?v={int(b.updated_at.timestamp() * 1000)}" if b.logo_data else None}
    if private:
        data.update(phone=b.phone, address=b.address)
    return data

def user_data(u):
    return {"username": u.get_username(), "name": u.get_full_name() or u.get_username(), "role": "Propriétaire" if u.is_superuser else "Employé"}

def pending(request):
    value = request.session.get("pending_auth")
    if not value or time.time() - value.get("at", 0) > 300:
        request.session.pop("pending_auth", None)
        return None
    return value

@require_GET
def health(request):
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")
    return JsonResponse({"status": "ok"})

@require_GET
@ensure_csrf_cookie
def bootstrap(request):
    b = brand()
    data = {"branding": brand_data(b, request.user.is_authenticated and request.user.is_superuser),
            "user": user_data(request.user) if request.user.is_authenticated else None}
    if not data["user"]:
        p = pending(request)
        if p:
            data["challenge"] = {"stage": p["stage"], "secret": p.get("secret")}
    response = JsonResponse(data)
    response["Cache-Control"] = "no-store"
    return response

@require_POST
def password_login(request):
    if request.user.is_authenticated:
        return error("Déconnectez-vous avant de changer de compte.", 409)
    d = body(request)
    username, password = d.get("username"), d.get("password")
    if not isinstance(username, str) or not isinstance(password, str) or not username.strip() or len(username)>150 or len(password)>512:
        return error("Identifiant ou mot de passe incorrect.", 401)
    username = username.strip()
    ip = request.META.get("REMOTE_ADDR", "unknown")
    if not throttle("ip", ip, limit=60) or not throttle("login", username.casefold()):
        return error("Trop de tentatives. Réessayez dans 15 minutes.", 429)
    u = authenticate(request, username=username, password=password)
    if not u or not u.is_active or not u.is_superuser:
        return error("Identifiant ou mot de passe incorrect.", 401)
    request.session.cycle_key()
    p = {"uid": u.pk, "at": time.time(), "stage": "verify"}
    if not OwnerSecurity.objects.filter(user=u).exists():
        p.update(stage="enroll", secret=pyotp.random_base32())
    request.session["pending_auth"] = p
    response = JsonResponse({"challenge": {"stage": p["stage"], "secret": p.get("secret")}})
    response["Cache-Control"] = "no-store"
    return response

@require_POST
def verify_otp(request):
    p = pending(request)
    if not p:
        return error("Vérification expirée. Reconnectez-vous.", 401)
    if not throttle("otp", p["uid"], limit=10):
        return error("Trop de tentatives. Réessayez dans 15 minutes.", 429)
    code = body(request).get("code")
    if not isinstance(code, str) or len(code) > 64:
        return error("Code incorrect.", 401)
    code = code.strip()
    codes = []
    with transaction.atomic():
        u = get_user_model().objects.select_for_update().filter(pk=p["uid"], is_active=True, is_superuser=True).first()
        if not u:
            return error("Compte indisponible.", 401)
        sec = OwnerSecurity.objects.select_for_update().filter(user=u).first()
        if p["stage"] == "enroll" and not sec:
            secret = p["secret"]
            step = matching_step(secret, code)
            if step is None:
                return error("Code incorrect.", 401)
            codes = [secrets.token_hex(6) for _ in range(8)]
            OwnerSecurity.objects.create(user=u, secret_encrypted=cipher().encrypt(secret.encode()).decode(),
                                        last_step=step, recovery_hashes=[make_password(c) for c in codes])
            AuditEvent.objects.create(actor=u, action="2fa.enabled")
        elif p["stage"] == "verify" and sec:
            try:
                secret = cipher().decrypt(sec.secret_encrypted.encode()).decode()
            except InvalidToken:
                return error("Configuration 2FA inaccessible. Contactez l'administrateur.", 503)
            step = matching_step(secret, code, sec.last_step)
            if step is not None:
                sec.last_step = step
                sec.save(update_fields=["last_step"])
            elif len(code) == 12:
                hashes = sec.recovery_hashes
                matched = next((i for i, h in enumerate(hashes) if check_password(code.lower(), h)), None)
                if matched is None:
                    return error("Code incorrect ou déjà utilisé.", 401)
                sec.recovery_hashes = hashes[:matched] + hashes[matched+1:]
                sec.save(update_fields=["recovery_hashes"])
                AuditEvent.objects.create(actor=u, action="2fa.recovery_used")
            else:
                return error("Code incorrect ou déjà utilisé.", 401)
        else:
            return error("Vérification expirée. Reconnectez-vous.", 409)
        AuditEvent.objects.create(actor=u, action="auth.login")
    request.session.pop("pending_auth", None)
    login(request, u, backend="django.contrib.auth.backends.ModelBackend")
    response = JsonResponse({"user": user_data(u), "recovery_codes": codes})
    response["Cache-Control"] = "no-store"
    return response

@require_POST
def logout_view(request):
    if request.user.is_authenticated:
        AuditEvent.objects.create(actor=request.user, action="auth.logout")
    logout(request)
    return JsonResponse({"ok": True})

@require_GET
def logo(request):
    b = brand()
    if not b.logo_data:
        return HttpResponse(status=404)
    response = HttpResponse(bytes(b.logo_data), content_type="image/png")
    response["Cache-Control"] = "no-cache"
    return response

@require_POST
def branding_update(request):
    if not request.user.is_authenticated or not request.user.is_superuser:
        return error("Accès réservé au propriétaire.", 403)
    source = request.POST if (request.content_type or "").startswith("multipart/") else body(request)
    fields = {}
    for key, max_len in [("app_name", 60), ("company_name", 120), ("phone", 30), ("address", 240)]:
        value = source.get(key)
        if not isinstance(value, str) or len(value.strip()) > max_len or (key == "app_name" and not value.strip()):
            return error("Vérifiez les informations saisies.")
        fields[key] = value.strip()
    image = request.FILES.get("logo")
    logo_bytes = None
    if image:
        if image.size > 2 * 1024 * 1024:
            return error("Logo limité à 2 Mo.")
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", Image.DecompressionBombWarning)
                with Image.open(image) as im:
                    if im.format not in ("PNG", "JPEG") or im.width * im.height > 4_000_000:
                        return error("Logo PNG/JPEG, 4 mégapixels maximum.")
                    im.load()
                    im.thumbnail((720, 720))
                    buf = io.BytesIO()
                    im.convert("RGBA").save(buf, format="PNG")
                    logo_bytes = buf.getvalue()
        except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError, Image.DecompressionBombWarning):
            return error("Image non valide.")
    elif source.get("remove_logo") == "1":
        logo_bytes = b""
    with transaction.atomic():
        b, _ = Branding.objects.select_for_update().get_or_create(pk=1)
        for key, value in fields.items():
            setattr(b, key, value)
        if logo_bytes is not None:
            b.logo_data = logo_bytes
        b.save()
        AuditEvent.objects.create(actor=request.user, action="branding.updated")
    return JsonResponse({"branding": brand_data(b, True)})
