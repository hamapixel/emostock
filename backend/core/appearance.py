"""Public login appearance; only the active owner may change the photo."""
import hashlib
import io
import warnings
from PIL import Image, ImageOps, UnidentifiedImageError
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import HttpResponse, JsonResponse
from django.views.decorators.http import require_GET, require_POST
from .models import AuditEvent, Branding, LoginAppearance

MAX_BYTES = 5 * 1024 * 1024
MAX_PIXELS = 24_000_000
MAX_DIMENSIONS = (1920, 1440)


def background_url():
    # Bootstrap needs only the version, never the image bytes.
    digest = LoginAppearance.objects.filter(pk=1).values_list("content_hash", flat=True).first()
    return f"/api/login-background/?v={digest[:20]}" if digest else None


def prepare_photo(upload):
    if upload.size > MAX_BYTES:
        raise ValidationError("Choisissez une image de 5 Mo maximum.")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(upload, formats=("JPEG","PNG","WEBP")) as im:
                if im.format not in ("JPEG", "PNG", "WEBP") or im.width * im.height > MAX_PIXELS or getattr(im, "is_animated", False):
                    raise ValidationError("Photo JPEG, PNG ou WebP fixe, 24 mégapixels maximum.")
                im.load()
                oriented = ImageOps.exif_transpose(im)
                oriented.thumbnail(MAX_DIMENSIONS, Image.Resampling.LANCZOS)
                # New pixels only: strip EXIF (including GPS), ICC, text and other metadata.
                rgba = oriented.convert("RGBA")
                photo = Image.new("RGB", rgba.size, "white")
                photo.paste(rgba, mask=rgba.getchannel("A"))
                buf = io.BytesIO()
                photo.save(buf, format="JPEG", quality=82, optimize=True, progressive=True)
                return buf.getvalue()
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombWarning, Image.DecompressionBombError):
        raise ValidationError("Image non valide.")


@require_GET
def login_background(request):
    data = LoginAppearance.objects.filter(pk=1).values_list("image_data", flat=True).first()
    if data is None:
        return HttpResponse(status=404)
    # This image is deliberately public (login precedes authentication).
    # API middleware forbids HTTP caching and the service worker bypasses /api/.
    response = HttpResponse(bytes(data), content_type="image/jpeg")
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response


@require_POST
def update_background(request):
    if not request.user.is_authenticated or not request.user.is_active or not request.user.is_superuser:
        return JsonResponse({"detail": "Accès réservé au propriétaire."}, status=403)
    images = request.FILES.getlist("image")
    remove = request.POST.get("remove") == "1"
    if (remove and images) or (not remove and len(images) != 1):
        return JsonResponse({"detail": "Choisissez une seule photo ou retirez la photo actuelle."}, status=400)
    try:
        data = None if remove else prepare_photo(images[0])
    except ValidationError as exc:
        return JsonResponse({"detail": exc.messages[0]}, status=400)
    with transaction.atomic():
        # Serialize changes to the singleton, including upload versus deletion.
        Branding.objects.select_for_update().get_or_create(pk=1)
        if remove:
            LoginAppearance.objects.filter(pk=1).delete()
        else:
            LoginAppearance.objects.update_or_create(pk=1, defaults={
                "image_data": data, "content_hash": hashlib.sha256(data).hexdigest(),
            })
        AuditEvent.objects.create(actor=request.user, action="login_background.removed" if remove else "login_background.updated")
        url = background_url()
    return JsonResponse({"login_background_url": url})
