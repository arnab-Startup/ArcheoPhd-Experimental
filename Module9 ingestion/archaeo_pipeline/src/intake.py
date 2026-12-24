"""Stage 1 — Image Intake: File hashing (duplicate/integrity), dimensions, and metadata."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any, Callable

from PIL import ExifTags, Image

GPS_IFD_TAG = 34853


def compute_sha256(file_path: Path) -> str:
    """Generate SHA-256 hash for duplicate detection and file integrity (does not classify category)."""
    digest = hashlib.sha256()
    with file_path.open("rb") as handle:
        while chunk := handle.read(65536):
            digest.update(chunk)
    return digest.hexdigest()


def extract_metadata(image: Image.Image) -> dict[str, Any]:
    """Extract dimensions and EXIF metadata safely."""
    meta: dict[str, Any] = {
        "has_exif": False,
        "has_gps": False,
        "gps_tag_count": 0,
        "camera_make": None,
        "camera_model": None,
        "datetime_original": None,
    }
    exif = image.getexif()
    if not exif:
        return meta

    meta["has_exif"] = True
    tags = ExifTags.TAGS
    for tag_id, val in exif.items():
        name = tags.get(tag_id, str(tag_id))
        if name == "Make":
            meta["camera_make"] = str(val).strip()
        elif name == "Model":
            meta["camera_model"] = str(val).strip()
        elif name == "DateTimeOriginal":
            meta["datetime_original"] = str(val).strip()

    try:
        gps_ifd = exif.get_ifd(GPS_IFD_TAG)
    except Exception:
        gps_ifd = {}

    if gps_ifd:
        meta["has_gps"] = True
        meta["gps_tag_count"] = len(gps_ifd)

    return meta


def ingest_image(
    image_path: str | Path,
    *,
    duplicate_lookup: Callable[[str], str | None] | None = None,
) -> dict[str, Any]:
    """Accept an archaeological image, compute integrity hash, detect duplicates, and extract metadata."""
    path = Path(image_path).resolve()
    if not path.is_file():
        raise FileNotFoundError(f"Image file not found: {path}")

    with Image.open(path) as img:
        width_px, height_px = img.size
        img_format = img.format or path.suffix.lstrip(".").upper()
        img_mode = img.mode
        exif = extract_metadata(img)

    sha256 = compute_sha256(path)
    duplicate_of = duplicate_lookup(sha256) if duplicate_lookup else None

    return {
        "image_id": path.stem,
        "file_name": path.name,
        "file_path": str(path),
        "file_bytes": path.stat().st_size,
        "sha256": sha256,
        "is_duplicate": duplicate_of is not None and duplicate_of != path.stem,
        "duplicate_of_image_id": duplicate_of if duplicate_of != path.stem else None,
        "width_px": int(width_px),
        "height_px": int(height_px),
        "format": str(img_format),
        "mode": str(img_mode),
        "exif": exif,
    }
