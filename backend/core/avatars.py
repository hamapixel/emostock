"""Small, metadata-free private account avatars stored in PostgreSQL."""
import io
import warnings

from django.core.exceptions import ValidationError
from PIL import Image, ImageOps, UnidentifiedImageError

from .models import AccountAvatar

MAX_BYTES = 5 * 1024 * 1024
MAX_PIXELS = 24_000_000
AVATAR_SIZE = (256, 256)


def avatar_url(user):
    # Only fetch the version, not the photo, during account serialization.
    digest = AccountAvatar.objects.filter(user=user).values_list("content_hash", flat=True).first()
    return f"/api/account/avatar/?v={digest}" if digest else None


def prepare_avatar(upload):
    if not 0 < upload.size <= MAX_BYTES:
        raise ValidationError("Choisissez une photo de 5 Mo maximum.")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(upload, formats=("JPEG", "PNG", "WEBP")) as image:
                if image.width * image.height > MAX_PIXELS or getattr(image, "is_animated", False):
                    raise ValidationError("Photo JPEG, PNG ou WebP fixe, 24 mégapixels maximum.")
                image.load()
                oriented = ImageOps.exif_transpose(image).convert("RGBA")
                cropped = ImageOps.fit(oriented, AVATAR_SIZE, Image.Resampling.LANCZOS)
                clean = Image.new("RGB", AVATAR_SIZE, "white")
                clean.paste(cropped, mask=cropped.getchannel("A"))
                buffer = io.BytesIO()
                # Fresh pixels only: no EXIF/GPS, profiles or embedded image data.
                clean.save(buffer, format="JPEG", quality=85, optimize=True)
                return buffer.getvalue()
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError, Image.DecompressionBombWarning, Image.DecompressionBombError):
        raise ValidationError("Photo invalide. Utilisez une image JPEG, PNG ou WebP.")
