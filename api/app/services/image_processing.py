"""Bounded multipart streaming, Pillow validation, EXIF removal, and JPEG normalization."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator
from dataclasses import dataclass
import io
import tempfile
from typing import BinaryIO
import warnings

from fastapi import Request
from PIL import Image, ImageOps, UnidentifiedImageError
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

from app.core.config import Settings
from app.core.errors import (
    ImageTooLargeError,
    InvalidImageContentError,
    InvalidImageDimensionsError,
    UnsupportedImageFormatError,
)

_SUPPORTED_PILLOW_FORMATS = ("JPEG", "PNG", "WEBP")
_MULTIPART_OVERHEAD_BYTES = 256 * 1024
_READ_CHUNK_BYTES = 64 * 1024
_SPOOL_RAM_THRESHOLD_BYTES = 2 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class ProcessedRoomImage:
    """Validated, orientation-corrected, metadata-free normalized JPEG output."""

    data: bytes
    width: int
    height: int
    size_bytes: int
    content_type: str = "image/jpeg"


def _detect_unsupported_container(header: bytes) -> str | None:
    """Identifies known unsupported file formats before passing bytes to image decoders."""
    if header.startswith((b"GIF87a", b"GIF89a")):
        return "GIF images are not supported."
    if header.startswith(b"BM"):
        return "BMP images are not supported."
    if header.startswith((b"II*\x00", b"MM\x00*")):
        return "TIFF images are not supported."
    if header.startswith(b"\x00\x00\x01\x00"):
        return "ICO images are not supported."
    if len(header) >= 12 and header[4:8] == b"ftyp":
        brand = header[8:12].lower()
        if brand in {b"heic", b"heix", b"hevc", b"hevx", b"mif1", b"msf1", b"avif", b"avis"}:
            return "HEIC/HEIF/AVIF images are not currently supported."
        return "Video or ISO container files are not supported."
    if header.startswith(b"%PDF-"):
        return "PDF documents are not supported."

    lowered = header.lstrip().lower()
    if lowered.startswith(b"<svg") or (lowered.startswith(b"<?xml") and b"<svg" in lowered):
        return "SVG images are not supported."
    return None


def _decode_and_normalize_sync(
    source_file: BinaryIO,
    *,
    min_dimension: int,
    max_dimension: int,
    max_pixels: int,
    output_max_dimension: int,
    jpeg_quality: int,
) -> ProcessedRoomImage:
    """Synchronously validates, strips metadata, rotates EXIF, resizes, and encodes RGB JPEG."""
    source_file.seek(0)
    header = source_file.read(512)
    if not header:
        raise InvalidImageContentError(message="Uploaded image file is empty.")

    unsupported_reason = _detect_unsupported_container(header)
    if unsupported_reason is not None:
        raise UnsupportedImageFormatError(message=unsupported_reason)

    source_file.seek(0)
    opened_img: Image.Image | None = None
    transposed_img: Image.Image | None = None
    rgb_img: Image.Image | None = None

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            try:
                opened_img = Image.open(source_file, formats=_SUPPORTED_PILLOW_FORMATS)
            except (Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
                raise InvalidImageDimensionsError(
                    message="Uploaded photograph exceeds safe decoded pixel limits."
                ) from exc
            except UnidentifiedImageError as exc:
                raise InvalidImageContentError(
                    message="Uploaded file content is not a valid JPEG, PNG, or WebP photograph."
                ) from exc
            except (OSError, SyntaxError, ValueError) as exc:
                raise InvalidImageContentError(
                    message="Uploaded photograph could not be read safely."
                ) from exc

            width, height = opened_img.size
            if width <= 0 or height <= 0:
                raise InvalidImageDimensionsError(message="Image dimensions must be positive.")
            if width * height > max_pixels:
                raise InvalidImageDimensionsError(
                    message=f"Image pixel count exceeds maximum allowed {max_pixels} pixels."
                )
            if width < min_dimension or height < min_dimension:
                raise InvalidImageDimensionsError(
                    message=f"Image width and height must each be at least {min_dimension} pixels."
                )
            if width > max_dimension or height > max_dimension:
                raise InvalidImageDimensionsError(
                    message=f"Image dimensions must not exceed {max_dimension} pixels."
                )
            if getattr(opened_img, "is_animated", False) or getattr(opened_img, "n_frames", 1) > 1:
                raise UnsupportedImageFormatError(
                    message="Animated or multi-frame images are not supported."
                )

            try:
                opened_img.load()
                transposed_img = ImageOps.exif_transpose(opened_img)
            except (Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
                raise InvalidImageDimensionsError(
                    message="Uploaded photograph exceeds safe decoded pixel limits."
                ) from exc
            except (OSError, SyntaxError, EOFError, ValueError) as exc:
                raise InvalidImageContentError(
                    message="Uploaded photograph appears corrupted or truncated."
                ) from exc

            working = transposed_img
            tw, th = working.size
            if min(tw, th) < min_dimension or max(tw, th) > max_dimension or tw * th > max_pixels:
                raise InvalidImageDimensionsError(
                    message="Image dimensions after orientation normalization violate permitted bounds."
                )

            has_alpha = working.mode in {"RGBA", "LA", "PA"} or (
                "transparency" in working.info and working.mode in {"P", "RGB", "L"}
            )
            if has_alpha:
                rgba = working.convert("RGBA")
                try:
                    canvas = Image.new("RGB", rgba.size, (255, 255, 255))
                    canvas.paste(rgba, mask=rgba.getchannel("A"))
                    rgb_img = canvas
                finally:
                    rgba.close()
            elif working.mode != "RGB":
                rgb_img = working.convert("RGB")
            else:
                rgb_img = working.copy()

            if max(rgb_img.size) > output_max_dimension:
                rgb_img.thumbnail(
                    (output_max_dimension, output_max_dimension),
                    Image.Resampling.LANCZOS,
                )

            # Clear all auxiliary metadata dicts and encode a clean baseline JPEG stream.
            rgb_img.info.clear()
            out_buffer = io.BytesIO()
            rgb_img.save(
                out_buffer,
                format="JPEG",
                quality=jpeg_quality,
                optimize=True,
            )
            out_bytes = out_buffer.getvalue()
            out_width, out_height = rgb_img.size

            return ProcessedRoomImage(
                data=out_bytes,
                width=out_width,
                height=out_height,
                size_bytes=len(out_bytes),
            )
    finally:
        if rgb_img is not None:
            rgb_img.close()
        if transposed_img is not None and transposed_img is not opened_img:
            transposed_img.close()
        if opened_img is not None:
            opened_img.close()


async def process_uploaded_room_image(
    request: Request,
    *,
    settings: Settings,
) -> ProcessedRoomImage:
    """Streams multipart `file` under strict size caps and normalizes image off the event loop."""
    max_file_bytes = settings.room_image_max_bytes
    max_body_bytes = max_file_bytes + _MULTIPART_OVERHEAD_BYTES

    content_type = request.headers.get("content-type", "")
    if "multipart/form-data" not in content_type.lower():
        raise InvalidImageContentError(
            message="Request Content-Type must be multipart/form-data."
        )

    raw_len = request.headers.get("content-length")
    if raw_len is not None:
        try:
            declared = int(raw_len)
        except ValueError as exc:
            raise InvalidImageContentError(message="Invalid Content-Length header.") from exc
        if declared > max_body_bytes:
            raise ImageTooLargeError(
                message=f"Uploaded photograph exceeds maximum allowed size of {max_file_bytes} bytes."
            )

    async def _bounded_stream() -> AsyncGenerator[bytes, None]:
        received = 0
        async for chunk in request.stream():
            if not chunk:
                continue
            received += len(chunk)
            if received > max_body_bytes:
                raise ImageTooLargeError(
                    message=f"Uploaded photograph exceeds maximum allowed size of {max_file_bytes} bytes."
                )
            yield chunk

    parser = MultiPartParser(
        request.headers,
        _bounded_stream(),
        max_files=1,
        max_fields=2,
        max_part_size=65_536,
    )

    try:
        form = await parser.parse()
    except ImageTooLargeError:
        raise
    except MultiPartException as exc:
        raise InvalidImageContentError(
            message="Invalid multipart upload payload or unexpected extra fields."
        ) from exc

    try:
        file_item = form.get("file")
        if not isinstance(file_item, UploadFile):
            raise InvalidImageContentError(
                message="Multipart form field 'file' is required and must be an image file."
            )

        with tempfile.SpooledTemporaryFile(
            max_size=min(max_file_bytes, _SPOOL_RAM_THRESHOLD_BYTES),
            mode="w+b",
        ) as spool:
            total_bytes = 0
            while True:
                chunk = await file_item.read(_READ_CHUNK_BYTES)
                if not chunk:
                    break
                total_bytes += len(chunk)
                if total_bytes > max_file_bytes:
                    raise ImageTooLargeError(
                        message=f"Uploaded photograph exceeds maximum allowed size of {max_file_bytes} bytes."
                    )
                spool.write(chunk)

            if total_bytes == 0:
                raise InvalidImageContentError(message="Uploaded image file is empty.")

            spool.seek(0)
            return await asyncio.to_thread(
                _decode_and_normalize_sync,
                spool,
                min_dimension=settings.room_image_min_dimension,
                max_dimension=settings.room_image_max_dimension,
                max_pixels=settings.room_image_max_pixels,
                output_max_dimension=settings.room_image_output_max_dimension,
                jpeg_quality=settings.room_image_jpeg_quality,
            )
    finally:
        await form.close()
