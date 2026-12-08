"""Decode bounded inputs without extracting client-controlled paths."""

import io
import json
from zipfile import ZipFile

import numpy as np
from PIL import Image, UnidentifiedImageError

MAX_PIXELS = 16_000_000
MAX_IMAGE_BYTES = 56_000_000
MAX_MAP_BYTES = 64_000
MAX_PARTS = 255


def decode(data: bytes, kind: str) -> Image.Image:
    limit = MAX_IMAGE_BYTES
    if len(data) > limit:
        raise ValueError(f"{kind} exceeds the upload limit")
    try:
        with Image.open(io.BytesIO(data)) as source:
            allowed = {"PNG", "BMP"} if kind == "Mask" else {"PNG", "JPEG"}
            if source.format not in allowed:
                raise ValueError(f"Unsupported {kind.lower()} image format")
            if source.width * source.height > MAX_PIXELS or min(source.size) < 16:
                raise ValueError(f"{kind} dimensions are outside the supported range")
            if kind != "Mask":
                return source.convert("RGB")
            if source.mode in {"L", "P"}:
                return Image.fromarray(np.asarray(source, dtype=np.uint8))
            rgb = np.asarray(source.convert("RGB"))
            red, green, blue = np.moveaxis(rgb, -1, 0)
            if not (
                (not green.any() and not blue.any())
                or (np.array_equal(red, green) and np.array_equal(red, blue))
            ):
                raise ValueError("Use an indexed, grayscale, or red-channel stencil mask")
            return Image.fromarray(red)
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise ValueError(f"{kind} could not be decoded") from exc


def mapping(data: bytes) -> dict[int, str]:
    if len(data) > MAX_MAP_BYTES:
        raise ValueError("Part map exceeds the upload limit")
    try:
        document = json.loads(data)
    except (ValueError, RecursionError) as exc:
        raise ValueError("Part map is not valid JSON") from exc
    if isinstance(document, dict) and len(document) == 1:
        document = next(iter(document.values()))
    if not isinstance(document, list) or not 1 <= len(document) <= MAX_PARTS:
        raise ValueError("Expected one list of parts with Name and StencilValue")
    parts: dict[int, str] = {}
    for row in document:
        if not isinstance(row, dict):
            raise ValueError("Each part must be an object")
        stencil, name = row.get("StencilValue"), row.get("Name")
        if (
            type(stencil) is not int
            or not 1 <= stencil <= 255
            or stencil in parts
            or not isinstance(name, str)
            or not 1 <= len(name.strip()) <= 200
            or any(ord(char) < 32 or 0xD800 <= ord(char) <= 0xDFFF for char in name)
        ):
            raise ValueError("Use unique stencil IDs from 1 to 255 and valid part names")
        parts[stencil] = name.strip()
    return parts


def zip_member(archive: ZipFile, name: str, limit: int = MAX_IMAGE_BYTES) -> bytes:
    entry = archive.getinfo(name)
    if entry.file_size > limit:
        raise ValueError(f"Archive member exceeds the size limit: {name}")
    with archive.open(entry) as member:
        data = member.read(limit + 1)
    if len(data) > limit:
        raise ValueError(f"Archive member exceeds the size limit: {name}")
    return data
