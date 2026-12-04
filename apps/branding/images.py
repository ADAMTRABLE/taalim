"""
Uploaded images are never trusted or stored as received. We identify the real format from the
bytes (not the filename or the browser's claim), accept only PNG and JPEG (no SVG: it can carry
scripts), refuse absurd sizes before decoding, then re-encode, which drops metadata and anything
smuggled into the file.
"""
from __future__ import annotations

import io

from django.core.exceptions import ValidationError
from PIL import Image, UnidentifiedImageError

MAX_UPLOAD_BYTES = 2 * 1024 * 1024
MAX_PIXELS = 25_000_000
LIMITS = {"logo": 600, "letterhead": 1800, "photo": 600}  # longest allowed side after downscaling


def process_upload(raw: bytes, kind: str) -> tuple[bytes, str]:
    if kind not in LIMITS:
        raise ValueError(kind)
    if not raw:
        raise ValidationError("The file is empty.")
    if len(raw) > MAX_UPLOAD_BYTES:
        raise ValidationError("That image is larger than 2 MB. Please use a smaller one.")
    try:
        probe = Image.open(io.BytesIO(raw))
        fmt = probe.format
        width, height = probe.size
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        raise ValidationError("That file is not a picture we can read. Please upload a PNG or JPEG image.")
    if fmt not in ("PNG", "JPEG"):
        raise ValidationError("Please upload a PNG or JPEG image.")
    if width * height > MAX_PIXELS:
        raise ValidationError("That image has too many pixels. Please use a smaller one.")
    if width < 16 or height < 16:
        raise ValidationError("That image is too small to use.")
    try:
        image = Image.open(io.BytesIO(raw))
        image.load()
    except (OSError, Image.DecompressionBombError):
        raise ValidationError("That image looks damaged. Please try another copy.")
    limit = LIMITS[kind]
    if max(image.size) > limit:
        image.thumbnail((limit, limit), Image.LANCZOS)
    out = io.BytesIO()
    if fmt == "PNG":
        image = image.convert("RGBA") if image.mode in ("RGBA", "LA", "P") else image.convert("RGB")
        image.save(out, format="PNG", optimize=True)
        return out.getvalue(), "image/png"
    image.convert("RGB").save(out, format="JPEG", quality=88, optimize=True)
    return out.getvalue(), "image/jpeg"
