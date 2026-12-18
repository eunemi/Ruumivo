"""Secure AI image input validation, metadata hygiene, and SSRF-safe remote image retrieval."""

from __future__ import annotations

import asyncio
from collections.abc import Iterable
import hashlib
import io
import ipaddress
import socket
from urllib.parse import urlsplit
import warnings

import httpx
from PIL import Image, ImageOps, UnidentifiedImageError

from app.ai.contracts import (
    AllowedImageMime,
    GeneratedImageArtifact,
    TrustedImageInput,
)
from app.ai.errors import (
    AIError,
    AIInvalidInputError,
    AIInvalidResponseError,
    AIRequestTimeoutError,
    AIProviderUnavailableError,
)
from app.core.config import Settings
from app.services.image_processing import _detect_unsupported_container

_PILLOW_TO_MIME: dict[str, AllowedImageMime] = {
    "JPEG": "image/jpeg",
    "PNG": "image/png",
    "WEBP": "image/webp",
}

_MIME_TO_PILLOW: dict[AllowedImageMime, str] = {
    "image/jpeg": "JPEG",
    "image/png": "PNG",
    "image/webp": "WEBP",
}

_CGNAT_NETWORK = ipaddress.IPv4Network("100.64.0.0/10")


def _check_is_public_ip(ip_str: str) -> bool:
    """Returns True strictly for globally routable unicast IP addresses."""
    try:
        addr = ipaddress.ip_address(ip_str)
    except ValueError:
        return False
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
        addr = addr.ipv4_mapped
    if isinstance(addr, ipaddress.IPv4Address) and addr in _CGNAT_NETWORK:
        return False
    return bool(
        addr.is_global
        and not addr.is_private
        and not addr.is_loopback
        and not addr.is_link_local
        and not addr.is_multicast
        and not addr.is_reserved
        and not addr.is_unspecified
    )


def _decode_pillow_image(
    raw_bytes: bytes,
    *,
    max_bytes: int,
    min_dimension: int,
    max_dimension: int,
    max_pixels: int,
    reject_unstripped_exif: bool,
    as_response_error: bool = False,
) -> tuple[AllowedImageMime, int, int, bytes]:
    """Validates container bytes safely with Pillow and rejects oversized/corrupt payloads."""
    if not raw_bytes:
        err_cls = AIInvalidResponseError if as_response_error else AIInvalidInputError
        raise err_cls(message="Image payload cannot be empty.")

    if len(raw_bytes) > max_bytes:
        err_cls = AIInvalidResponseError if as_response_error else AIInvalidInputError
        raise err_cls(
            message=f"Image payload ({len(raw_bytes)} bytes) exceeds allowed {max_bytes} byte limit."
        )

    unsupported_reason = _detect_unsupported_container(raw_bytes[:512])
    if unsupported_reason is not None:
        err_cls = AIInvalidResponseError if as_response_error else AIInvalidInputError
        raise err_cls(message=unsupported_reason)

    img: Image.Image | None = None
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            try:
                img = Image.open(io.BytesIO(raw_bytes), formats=("JPEG", "PNG", "WEBP"))
            except (Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
                err_cls = AIInvalidResponseError if as_response_error else AIInvalidInputError
                raise err_cls(message="Image exceeds safe decoded pixel limits.") from exc
            except UnidentifiedImageError as exc:
                err_cls = AIInvalidResponseError if as_response_error else AIInvalidInputError
                raise err_cls(
                    message="Image bytes could not be decoded as JPEG, PNG, or WebP."
                ) from exc

            width, height = img.size
            if (
                width < min_dimension
                or height < min_dimension
                or width > max_dimension
                or height > max_dimension
            ):
                err_cls = AIInvalidResponseError if as_response_error else AIInvalidInputError
                raise err_cls(
                    message="Image resolution is outside permitted AI processing bounds."
                )
            if width * height > max_pixels:
                err_cls = AIInvalidResponseError if as_response_error else AIInvalidInputError
                raise err_cls(message="Image pixel count exceeds maximum allowed bound.")
            if getattr(img, "is_animated", False) and getattr(img, "n_frames", 1) > 1:
                err_cls = AIInvalidResponseError if as_response_error else AIInvalidInputError
                raise err_cls(message="Animated images are not supported for AI room processing.")

            fmt = (img.format or "").upper()
            mime = _PILLOW_TO_MIME.get(fmt)
            if mime is None:
                err_cls = AIInvalidResponseError if as_response_error else AIInvalidInputError
                raise err_cls(message="Decoded image format is not supported.")

            exif = img.getexif()
            has_exif = bool(exif and len(exif) > 0)
            has_sensitive_info = bool(
                has_exif or "exif" in img.info or "gps" in img.info or "xmp" in img.info
            )
            if reject_unstripped_exif and has_sensitive_info:
                raise AIInvalidInputError(
                    message="Input image must be stripped of EXIF/XMP metadata before AI transmission."
                )

            img.load()
            # Apply orientation correction and re-encode only when metadata removal is needed,
            # avoiding unnecessary recompression on clean payloads.
            if as_response_error and has_sensitive_info:
                out_buf = io.BytesIO()
                transposed = ImageOps.exif_transpose(img)
                try:
                    width, height = transposed.size
                    if (
                        width < min_dimension
                        or height < min_dimension
                        or width > max_dimension
                        or height > max_dimension
                        or width * height > max_pixels
                    ):
                        raise AIInvalidResponseError(
                            message="Normalized generated image dimensions fall outside permitted bounds."
                        )
                    save_img = (
                        transposed.convert("RGB")
                        if fmt == "JPEG" and transposed.mode != "RGB"
                        else transposed
                    )
                    try:
                        save_img.save(out_buf, format=fmt)
                    finally:
                        if save_img is not transposed:
                            save_img.close()
                finally:
                    if transposed is not img:
                        transposed.close()
                cleaned_bytes = out_buf.getvalue()
            else:
                cleaned_bytes = raw_bytes

            return mime, width, height, cleaned_bytes
    except AIError:
        raise
    except (OSError, SyntaxError, ValueError) as exc:
        err_cls = AIInvalidResponseError if as_response_error else AIInvalidInputError
        raise err_cls(message="Image bytes failed safe decoding verification.") from exc
    finally:
        if img is not None:
            img.close()


def validate_trusted_input_image(
    raw_bytes: bytes,
    *,
    settings: Settings,
    capability_max_bytes: int | None = None,
    require_stripped_metadata: bool = True,
) -> TrustedImageInput:
    """Validates trusted backend image bytes against configured AI limits before adapter calls."""
    effective_max_bytes = (
        min(settings.ai_max_input_image_bytes, capability_max_bytes)
        if capability_max_bytes is not None
        else settings.ai_max_input_image_bytes
    )
    mime, width, height, verified_bytes = _decode_pillow_image(
        raw_bytes,
        max_bytes=effective_max_bytes,
        min_dimension=settings.room_image_min_dimension,
        max_dimension=settings.room_image_max_dimension,
        max_pixels=settings.room_image_max_pixels,
        reject_unstripped_exif=require_stripped_metadata,
        as_response_error=False,
    )
    digest = hashlib.sha256(verified_bytes).hexdigest()
    return TrustedImageInput(
        data=verified_bytes,
        content_type=mime,
        width=width,
        height=height,
        size_bytes=len(verified_bytes),
        sha256=digest,
        metadata_stripped=True,
    )


def validate_generated_image_output(
    raw_bytes: bytes,
    *,
    settings: Settings,
    provider: str,
    model_id: str,
    provider_request_id: str | None = None,
    source_reference: str | None = None,
    max_output_bytes: int | None = None,
) -> GeneratedImageArtifact:
    """Validates provider-returned image bytes before handing them back cleanly."""
    bounded_max = max_output_bytes or settings.ai_max_input_image_bytes
    try:
        mime, width, height, clean_bytes = _decode_pillow_image(
            raw_bytes,
            max_bytes=bounded_max,
            min_dimension=64,
            max_dimension=settings.room_image_max_dimension,
            max_pixels=settings.room_image_max_pixels,
            reject_unstripped_exif=False,
            as_response_error=True,
        )
    except AIInvalidResponseError as exc:
        raise AIInvalidResponseError(
            message=exc.message,
            provider=provider,
            model_id=model_id,
            provider_request_id=provider_request_id,
        ) from exc

    digest = hashlib.sha256(clean_bytes).hexdigest()
    return GeneratedImageArtifact(
        data=clean_bytes,
        content_type=mime,
        width=width,
        height=height,
        size_bytes=len(clean_bytes),
        sha256=digest,
        source_reference=source_reference,
    )


def validate_remote_output_url(
    raw_url: str,
    *,
    allowed_hosts: Iterable[str],
    provider: str,
    model_id: str,
) -> str:
    """Validates a provider-supplied remote output URL against SSRF and scheme rules."""
    cleaned = raw_url.strip()
    if not cleaned or any(ch.isspace() for ch in cleaned):
        raise AIInvalidResponseError(
            message="Remote output image URL is malformed.",
            provider=provider,
            model_id=model_id,
        )
    parsed = urlsplit(cleaned)
    if parsed.scheme.lower() != "https":
        raise AIInvalidResponseError(
            message="Remote output image URL must use https scheme.",
            provider=provider,
            model_id=model_id,
        )
    if parsed.username is not None or parsed.password is not None or parsed.fragment:
        raise AIInvalidResponseError(
            message="Remote output image URL contains forbidden credentials or fragment.",
            provider=provider,
            model_id=model_id,
        )
    hostname = (parsed.hostname or "").lower().rstrip(".")
    if not hostname:
        raise AIInvalidResponseError(
            message="Remote output image URL must specify a hostname.",
            provider=provider,
            model_id=model_id,
        )
    try:
        ipaddress.ip_address(hostname)
    except ValueError:
        pass
    else:
        raise AIInvalidResponseError(
            message="Remote output image URL cannot target raw IP literals.",
            provider=provider,
            model_id=model_id,
        )

    normalized_allowlist = {host.strip().lower().rstrip(".") for host in allowed_hosts if host.strip()}
    if hostname not in normalized_allowlist:
        raise AIInvalidResponseError(
            message="Remote output image URL hostname is not on the approved provider allowlist.",
            provider=provider,
            model_id=model_id,
        )
    if parsed.port not in (None, 443):
        raise AIInvalidResponseError(
            message="Remote output image URL must use standard HTTPS port 443.",
            provider=provider,
            model_id=model_id,
        )
    return cleaned


def _resolve_and_verify_public_ips(hostname: str, *, provider: str, model_id: str) -> None:
    """Resolves hostname and fails closed if any A/AAAA record resolves outside global unicast space."""
    try:
        addrinfo = socket.getaddrinfo(hostname, 443, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise AIProviderUnavailableError(
            message="Could not resolve approved AI output hostname.",
            safe_to_auto_retry=False,
            outcome_uncertain=True,
            provider=provider,
            model_id=model_id,
        ) from exc

    ips = [entry[4][0] for entry in addrinfo if entry and entry[4]]
    if not ips or not all(_check_is_public_ip(ip) for ip in ips):
        raise AIInvalidResponseError(
            message="Remote output URL resolved to a non-public or blocked network address.",
            provider=provider,
            model_id=model_id,
        )


async def fetch_verified_remote_image(
    raw_url: str,
    *,
    settings: Settings,
    allowed_hosts: Iterable[str],
    provider: str,
    model_id: str,
    http_client: httpx.AsyncClient | None = None,
    provider_request_id: str | None = None,
    max_output_bytes: int | None = None,
    timeout_seconds: float | None = None,
) -> GeneratedImageArtifact:
    """Downloads a generated image from an allowlisted HTTPS URL with SSRF, redirect, and byte caps."""
    validated_url = validate_remote_output_url(
        raw_url,
        allowed_hosts=allowed_hosts,
        provider=provider,
        model_id=model_id,
    )
    hostname = (urlsplit(validated_url).hostname or "").lower().rstrip(".")
    await asyncio.to_thread(
        _resolve_and_verify_public_ips,
        hostname,
        provider=provider,
        model_id=model_id,
    )

    byte_cap = max_output_bytes or settings.ai_max_input_image_bytes
    effective_timeout = timeout_seconds or settings.ai_request_timeout_seconds
    owns_client = http_client is None
    client = http_client or httpx.AsyncClient(
        timeout=httpx.Timeout(effective_timeout),
        follow_redirects=False,
    )
    buf = bytearray()
    try:
        try:
            async with client.stream(
                "GET",
                validated_url,
                follow_redirects=False,
            ) as response:
                if response.is_redirect or response.status_code != 200:
                    raise AIInvalidResponseError(
                        message="Approved remote output image URL did not return HTTP 200 OK.",
                        provider=provider,
                        model_id=model_id,
                        provider_request_id=provider_request_id,
                    )
                content_type = response.headers.get("content-type", "").split(";")[0].strip().lower()
                if content_type and content_type not in _MIME_TO_PILLOW:
                    raise AIInvalidResponseError(
                        message="Remote output image returned unsupported Content-Type.",
                        provider=provider,
                        model_id=model_id,
                        provider_request_id=provider_request_id,
                    )
                async for chunk in response.aiter_bytes(chunk_size=65536):
                    buf.extend(chunk)
                    if len(buf) > byte_cap:
                        raise AIInvalidResponseError(
                            message="Remote output image exceeded maximum permitted byte size.",
                            provider=provider,
                            model_id=model_id,
                            provider_request_id=provider_request_id,
                        )
        except httpx.TimeoutException as exc:
            raise AIRequestTimeoutError(
                message="Timed out while fetching remote AI output image.",
                outcome_uncertain=True,
                safe_to_auto_retry=False,
                provider=provider,
                model_id=model_id,
                provider_request_id=provider_request_id,
            ) from exc
        except httpx.HTTPError as exc:
            raise AIProviderUnavailableError(
                message="Failed retrieving generated image from approved provider URL.",
                safe_to_auto_retry=False,
                outcome_uncertain=True,
                provider=provider,
                model_id=model_id,
                provider_request_id=provider_request_id,
            ) from exc
    finally:
        if owns_client:
            await client.aclose()

    return validate_generated_image_output(
        bytes(buf),
        settings=settings,
        provider=provider,
        model_id=model_id,
        provider_request_id=provider_request_id,
        max_output_bytes=byte_cap,
    )
