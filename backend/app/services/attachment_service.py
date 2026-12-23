"""Everything about turning an upload into a safe stored image."""

import io
import logging
import re
import uuid
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageOps

from app.core.config import settings

logger = logging.getLogger(__name__)

# What we accept, decided by what the file really is: (content type, extension)
ALLOWED_FORMATS = {
    "PNG": ("image/png", ".png"),
    "JPEG": ("image/jpeg", ".jpg"),
    "WEBP": ("image/webp", ".webp"),
}
STORED_NAME = re.compile(r"[0-9a-f]{32}\.(png|jpg|webp)")


class UploadRejected(Exception):
    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.message = message


@dataclass(frozen=True)
class CleanImage:
    data: bytes
    content_type: str
    extension: str
    width: int
    height: int


def _normalise_mode(image: Image.Image, image_format: str) -> Image.Image:
    """Use a simple colour mode, so saving never fails or keeps palette surprises."""
    mode = image.mode
    if image_format == "JPEG":
        return image if mode in ("RGB", "L") else image.convert("RGB")
    if mode in ("RGB", "RGBA"):
        return image
    if mode in ("L", "LA"):
        if image_format == "PNG":
            return image
        return image.convert("RGBA" if mode == "LA" else "RGB")
    has_alpha = mode in ("PA", "RGBa", "La") or "transparency" in image.info
    return image.convert("RGBA" if has_alpha else "RGB")


def clean_image(raw: bytes) -> CleanImage:
    """Check that `raw` is a real PNG, JPEG or WebP and return a fresh, metadata-free copy.

    The copy is built from decoded pixels only, so EXIF, GPS data, text chunks, embedded
    profiles and any payload hidden in the original file do not survive.
    """
    if not raw:
        raise UploadRejected(422, "The file is empty")
    try:
        with Image.open(io.BytesIO(raw)) as opened:
            image_format = opened.format
            if image_format not in ALLOWED_FORMATS:
                raise UploadRejected(415, "Only PNG, JPEG and WebP images are allowed")
            # The header is read at this point, but the pixels are not decoded yet
            if opened.width * opened.height > settings.upload_max_pixels:
                raise UploadRejected(422, "The image is too large (too many pixels)")
            opened.load()  # decodes the first frame; broken or truncated files fail here
            image = ImageOps.exif_transpose(opened)  # applies the camera orientation
            image = _normalise_mode(image, image_format)
            limit = settings.upload_max_dimension
            image.thumbnail((limit, limit))
            # A brand-new image built from raw pixels carries none of the original's metadata
            clean = Image.frombytes(image.mode, image.size, image.tobytes())
    except UploadRejected:
        raise
    except Exception as exc:  # untrusted input: any parsing failure means "not a valid image"
        logger.info("Upload rejected: %s", exc.__class__.__name__)
        raise UploadRejected(422, "That file is not a valid image") from exc

    buffer = io.BytesIO()
    if image_format == "JPEG":
        clean.save(buffer, "JPEG", quality=85, optimize=True)
    elif image_format == "PNG":
        clean.save(buffer, "PNG", optimize=True)
    else:
        clean.save(buffer, "WEBP", quality=85)
    content_type, extension = ALLOWED_FORMATS[image_format]
    return CleanImage(buffer.getvalue(), content_type, extension, clean.width, clean.height)


def safe_display_name(original: str | None, extension: str) -> str:
    """A name that is safe to show and to put in a header. The extension always matches the
    real image type, whatever the user's file was called."""
    name = (original or "").replace("\\", "/").split("/")[-1]
    stem = Path(name).stem
    stem = re.sub(r"[^\w .()-]", "", stem).strip(" .")[:60]
    return f"{stem or 'screenshot'}{extension}"


def new_stored_name(extension: str) -> str:
    return f"{uuid.uuid4().hex}{extension}"


def file_path(stored_name: str) -> Path:
    """The only place a path is built. A name that is not exactly what we generate is refused."""
    if not STORED_NAME.fullmatch(stored_name):
        raise ValueError("Invalid stored file name")
    return Path(settings.upload_dir) / stored_name


def write_file(stored_name: str, data: bytes) -> None:
    target = file_path(stored_name)
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.parent / f"{stored_name}.part"
    partial.write_bytes(data)
    partial.replace(target)  # atomic, so a half-written file is never served


def remove_file(stored_name: str) -> None:
    file_path(stored_name).unlink(missing_ok=True)
