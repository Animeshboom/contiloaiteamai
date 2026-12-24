"""Check an uploaded picture by its content and re-encode it, so nothing but the pixels is stored."""
import io

from PIL import Image, ImageOps, UnidentifiedImageError

from app.core.errors import ValidationFailed

MAX_BYTES = 5 * 1024 * 1024
MAX_SIDE = 8000
MAX_PIXELS = 40_000_000
FORMATS = ("JPEG", "PNG", "WEBP")
_NOT_AN_IMAGE = "Choose a JPEG, PNG or WebP image."


def _open(data: bytes) -> Image.Image:
    if not data:
        raise ValidationFailed("The file is empty.")
    if len(data) > MAX_BYTES:
        raise ValidationFailed("The image is larger than 5 MB.")
    try:
        img = Image.open(io.BytesIO(data), formats=FORMATS)  # reads the header only
        width, height = img.size
        if width > MAX_SIDE or height > MAX_SIDE or width * height > MAX_PIXELS:
            raise ValidationFailed(f"The image is too large. Keep each side under {MAX_SIDE} pixels.")
        img.load()
        img = ImageOps.exif_transpose(img)
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, SyntaxError, ValueError) as e:
        raise ValidationFailed(_NOT_AN_IMAGE) from e
    return img.convert("RGBA" if img.has_transparency_data else "RGB")


def _webp(img: Image.Image) -> bytes:
    out = io.BytesIO()
    img.save(out, "WEBP", quality=84, method=4)
    return out.getvalue()


def _fit_width(img: Image.Image, width: int) -> Image.Image:
    if img.width <= width:
        return img
    return img.resize((width, round(img.height * width / img.width)), Image.Resampling.LANCZOS)


def banner(data: bytes) -> tuple[bytes, bytes, int, int]:
    """(full image, thumbnail, width, height) of a landscape banner."""
    img = _open(data)
    if img.width < 960 or img.height < 320:
        raise ValidationFailed("A banner must be at least 960 × 320 pixels.")
    if img.width < img.height * 1.5:
        raise ValidationFailed("A banner must be landscape, at least one and a half times as wide as it is tall.")
    full = _fit_width(img, 2400)
    return _webp(full), _webp(_fit_width(img, 640)), full.width, full.height


def photo(data: bytes) -> bytes:
    """A square profile photo, cropped from the centre."""
    img = _open(data)
    if min(img.size) < 128:
        raise ValidationFailed("A photo must be at least 128 × 128 pixels.")
    side = min(512, min(img.size))
    return _webp(ImageOps.fit(img, (side, side), Image.Resampling.LANCZOS))
