"""Catalogue image processing, immutable object path builders, and Storage repository (PART 13.6)."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import hashlib
import io
import math
import re
import tempfile
from typing import Any, BinaryIO, Protocol
from uuid import UUID, uuid4
import warnings

from fastapi import status
from PIL import Image, ImageOps, UnidentifiedImageError
from supabase import AsyncClient

from app.core.errors import (
    AppError,
    ImageTooLargeError,
    InvalidImageContentError,
    InvalidImageDimensionsError,
    UnsupportedImageFormatError,
)
from app.core.logging import get_logger
from app.schemas.media import (
    APPROVAL_RIGHTS_STATUSES,
    CATALOGUE_IMAGE_MAX_BYTES,
    CATALOGUE_IMAGE_MAX_DIM,
    CATALOGUE_IMAGE_MAX_PIXELS,
    CATALOGUE_IMAGE_MIN_DIM,
    CATALOGUE_MEDIA_BUCKET,
    CATALOGUE_SIGNED_URL_TTL_SECONDS,
    AdminProductImageResponse,
    CategoryImageResponse,
    MediaLibraryItemResponse,
    MediaLibraryListResponse,
    ProductImageReorderRequest,
    ProductImageUpdateRequest,
    PublicCategoryImageDeliveryResponse,
    PublicProductImageDeliveryItem,
    PublicProductImagesDeliveryResponse,
)
from app.services.image_processing import _detect_unsupported_container

_logger = get_logger("ruumivo.api.catalogue_images")
_SUPPORTED_FORMATS = ("JPEG", "PNG", "WEBP")
_WEBP_QUALITY = 85
_DERIVATIVE_BOUNDS = (
    ("thumb", 320),
    ("card", 640),
    ("detail", 1600),
    ("full", 2048),
)
_PROCESS_SEMAPHORE = asyncio.Semaphore(4)
_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


def _err(status_code: int, code: str, message: str) -> AppError:
    return AppError(
        status_code=status_code,
        code=code,
        message=message,
        headers={"Cache-Control": "private, no-store"},
    )


def sanitize_display_filename(raw: str | None) -> str:
    if not raw:
        return "upload"
    base = raw.rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
    cleaned = _SAFE_FILENAME_RE.sub("_", base).strip("._")[:120]
    return cleaned or "upload"


@dataclass(frozen=True, slots=True)
class CatalogueMediaPaths:
    full_path: str
    thumbnail_path: str
    card_path: str
    detail_path: str

    def all_paths(self) -> tuple[str, ...]:
        return (self.full_path, self.thumbnail_path, self.card_path, self.detail_path)


def build_product_media_paths(
    *,
    product_id: UUID,
    media_id: UUID,
    revision_id: UUID,
    variant_id: UUID | None = None,
) -> CatalogueMediaPaths:
    if variant_id is not None:
        prefix = f"variants/{product_id}/{variant_id}/{media_id}/{revision_id}"
    else:
        prefix = f"products/{product_id}/{media_id}/{revision_id}"
    return CatalogueMediaPaths(
        full_path=f"{prefix}.webp",
        thumbnail_path=f"{prefix}_thumb.webp",
        card_path=f"{prefix}_card.webp",
        detail_path=f"{prefix}_detail.webp",
    )


def build_category_media_paths(
    *,
    category_id: UUID,
    media_id: UUID,
    revision_id: UUID,
) -> CatalogueMediaPaths:
    prefix = f"categories/{category_id}/{media_id}/{revision_id}"
    return CatalogueMediaPaths(
        full_path=f"{prefix}.webp",
        thumbnail_path=f"{prefix}_thumb.webp",
        card_path=f"{prefix}_card.webp",
        detail_path=f"{prefix}_detail.webp",
    )


@dataclass(frozen=True, slots=True)
class ProcessedCatalogueMedia:
    thumb_bytes: bytes
    card_bytes: bytes
    detail_bytes: bytes
    full_bytes: bytes
    width: int
    height: int
    size_bytes: int
    content_sha256: str
    content_type: str = "image/webp"


def _encode_webp_derivative(img: Image.Image, max_dim: int, *, preserve_alpha: bool) -> bytes:
    working = img.copy()
    try:
        # Never upscale smaller source images; preserve aspect ratio without cropping.
        if max(working.size) > max_dim:
            working.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
        working.info.clear()
        buf = io.BytesIO()
        save_img = working if preserve_alpha or working.mode == "RGB" else working.convert("RGB")
        try:
            save_img.save(
                buf,
                format="WEBP",
                quality=_WEBP_QUALITY,
                method=4,
            )
            return buf.getvalue()
        finally:
            if save_img is not working:
                save_img.close()
    finally:
        working.close()


def process_catalogue_image_sync(
    source_file: BinaryIO,
    *,
    min_dimension: int = CATALOGUE_IMAGE_MIN_DIM,
    max_dimension: int = CATALOGUE_IMAGE_MAX_DIM,
    max_pixels: int = CATALOGUE_IMAGE_MAX_PIXELS,
) -> ProcessedCatalogueMedia:
    """Validates actual content, strips EXIF/metadata, keeps alpha & ratio, emits 4 WebP derivatives."""
    source_file.seek(0)
    header = source_file.read(512)
    if not header:
        raise InvalidImageContentError(message="Uploaded image file is empty.")

    unsupported_reason = _detect_unsupported_container(header)
    if unsupported_reason is not None:
        raise UnsupportedImageFormatError(message=unsupported_reason)

    # Reject obvious executable headers early.
    if header.startswith((b"MZ", b"\x7fELF", b"\xfe\xed\xfa", b"\xcf\xfa\xed\xfe")):
        raise UnsupportedImageFormatError(message="Executable files are not permitted.")

    source_file.seek(0)
    opened: Image.Image | None = None
    transposed: Image.Image | None = None
    normalized: Image.Image | None = None
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            try:
                opened = Image.open(source_file, formats=_SUPPORTED_FORMATS)
            except (Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
                raise InvalidImageDimensionsError(
                    message="Uploaded image exceeds safe decoded pixel limits."
                ) from exc
            except UnidentifiedImageError as exc:
                raise InvalidImageContentError(
                    message="File content is not a valid JPEG, PNG, or WebP image."
                ) from exc
            except (OSError, SyntaxError, ValueError) as exc:
                raise InvalidImageContentError(
                    message="Uploaded image could not be decoded safely."
                ) from exc

            width, height = opened.size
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
            if getattr(opened, "is_animated", False) or getattr(opened, "n_frames", 1) > 1:
                raise UnsupportedImageFormatError(
                    message="Animated or multi-frame images are not supported."
                )

            try:
                opened.load()
                transposed = ImageOps.exif_transpose(opened)
            except (Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
                raise InvalidImageDimensionsError(
                    message="Uploaded image exceeds safe decoded pixel limits."
                ) from exc
            except (OSError, SyntaxError, EOFError, ValueError) as exc:
                raise InvalidImageContentError(
                    message="Uploaded image appears corrupted or truncated."
                ) from exc

            tw, th = transposed.size
            if min(tw, th) < min_dimension or max(tw, th) > max_dimension or tw * th > max_pixels:
                raise InvalidImageDimensionsError(
                    message="Image dimensions after EXIF orientation exceed permitted bounds."
                )

            preserve_alpha = transposed.mode in {"RGBA", "LA", "PA"} or (
                "transparency" in transposed.info and transposed.mode in {"P", "RGB", "L"}
            )
            normalized = transposed.convert("RGBA") if preserve_alpha else transposed.convert("RGB")
            normalized.info.clear()

            # Compute derivatives without upscaling; full (max 2048px) determines canonical dimensions.
            full_img = normalized.copy()
            try:
                if max(full_img.size) > 2048:
                    full_img.thumbnail((2048, 2048), Image.Resampling.LANCZOS)
                full_w, full_h = full_img.size
            finally:
                full_img.close()

            encoded: dict[str, bytes] = {}
            for name, bound in _DERIVATIVE_BOUNDS:
                encoded[name] = _encode_webp_derivative(normalized, bound, preserve_alpha=preserve_alpha)

            full_bytes = encoded["full"]
            return ProcessedCatalogueMedia(
                thumb_bytes=encoded["thumb"],
                card_bytes=encoded["card"],
                detail_bytes=encoded["detail"],
                full_bytes=full_bytes,
                width=full_w,
                height=full_h,
                size_bytes=len(full_bytes),
                content_sha256=hashlib.sha256(full_bytes).hexdigest(),
            )
    finally:
        if normalized is not None:
            normalized.close()
        if transposed is not None and transposed is not opened:
            transposed.close()
        if opened is not None:
            opened.close()


class CatalogueImageService:
    """Concurrency-bounded asynchronous wrapper around Pillow catalogue image processing."""

    @staticmethod
    async def process_bytes(raw_bytes: bytes) -> ProcessedCatalogueMedia:
        if len(raw_bytes) == 0:
            raise InvalidImageContentError(message="Uploaded image file is empty.")
        if len(raw_bytes) > CATALOGUE_IMAGE_MAX_BYTES:
            raise ImageTooLargeError(
                message=f"Image exceeds maximum allowed size of {CATALOGUE_IMAGE_MAX_BYTES} bytes."
            )
        async with _PROCESS_SEMAPHORE:
            with tempfile.SpooledTemporaryFile(max_size=2 * 1024 * 1024, mode="w+b") as spool:
                spool.write(raw_bytes)
                spool.seek(0)
                return await asyncio.to_thread(process_catalogue_image_sync, spool)


def _map_media_outcome(outcome: str, detail: str | None = None) -> None:
    if outcome == "forbidden":
        raise _err(status.HTTP_403_FORBIDDEN, "ADMIN_PERMISSION_DENIED", "You do not have permission for this media action.")
    if outcome == "rights_approval_disabled":
        raise _err(
            status.HTTP_403_FORBIDDEN,
            "MEDIA_RIGHTS_APPROVAL_DISABLED",
            "Image rights approval is disabled until the catalogue.media.approve_rights permission is approved.",
        )
    if outcome == "not_found":
        raise _err(status.HTTP_404_NOT_FOUND, "MEDIA_OR_RESOURCE_NOT_FOUND", "Requested product, category, or media record was not found.")
    if outcome == "invalid_variant":
        raise _err(status.HTTP_404_NOT_FOUND, "VARIANT_NOT_FOUND", "Variant was not found for this product.")
    if outcome == "gallery_limit_exceeded":
        raise _err(status.HTTP_409_CONFLICT, "GALLERY_LIMIT_EXCEEDED", detail or "Gallery image limit reached.")
    if outcome == "published_integrity_violation":
        raise _err(
            status.HTTP_409_CONFLICT,
            "PUBLISHED_MEDIA_INTEGRITY_VIOLATION",
            "Operation would invalidate mandatory primary verified media on a published product.",
        )
    if outcome == "invalid_reorder_set":
        raise _err(status.HTTP_400_BAD_REQUEST, "INVALID_REORDER_SET", "Reorder list must match all active images in the selected scope.")
    if outcome == "conflict":
        raise _err(status.HTTP_409_CONFLICT, "MEDIA_CONFLICT", "Media record was modified concurrently. Refresh and retry.")
    if outcome == "validation_failed":
        raise _err(status.HTTP_400_BAD_REQUEST, "MEDIA_VALIDATION_FAILED", detail or "Invalid media metadata.")


class CatalogueMediaBackend(Protocol):
    async def list_product_images(self, product_id: UUID, *, variant_id: UUID | None = None) -> list[AdminProductImageResponse]: ...
    async def get_product_image(self, product_id: UUID, image_id: UUID) -> AdminProductImageResponse: ...
    async def create_product_image(
        self,
        *,
        actor_user_id: UUID,
        product_id: UUID,
        variant_id: UUID | None,
        alt_text: str,
        image_role: str,
        processed: ProcessedCatalogueMedia,
        source_reference: str | None,
        source_attribution: str | None,
        license_reference: str | None,
        usage_restrictions: str | None,
        request_id: str | None,
    ) -> AdminProductImageResponse: ...
    async def update_product_image(
        self,
        *,
        actor_user_id: UUID,
        product_id: UUID,
        image_id: UUID,
        payload: ProductImageUpdateRequest,
        request_id: str | None,
    ) -> AdminProductImageResponse: ...
    async def set_primary_product_image(
        self,
        *,
        actor_user_id: UUID,
        product_id: UUID,
        image_id: UUID,
        request_id: str | None,
    ) -> AdminProductImageResponse: ...
    async def reorder_product_images(
        self,
        *,
        actor_user_id: UUID,
        product_id: UUID,
        payload: ProductImageReorderRequest,
        request_id: str | None,
    ) -> int: ...
    async def replace_product_image(
        self,
        *,
        actor_user_id: UUID,
        product_id: UUID,
        image_id: UUID,
        expected_updated_at: str | None,
        processed: ProcessedCatalogueMedia,
        request_id: str | None,
    ) -> AdminProductImageResponse: ...
    async def delete_product_image(
        self,
        *,
        actor_user_id: UUID,
        product_id: UUID,
        image_id: UUID,
        request_id: str | None,
    ) -> None: ...
    async def get_category_image(self, category_id: UUID) -> CategoryImageResponse: ...
    async def set_category_image(
        self,
        *,
        actor_user_id: UUID,
        category_id: UUID,
        alt_text: str,
        processed: ProcessedCatalogueMedia,
        source_reference: str | None,
        source_attribution: str | None,
        license_reference: str | None,
        usage_restrictions: str | None,
        request_id: str | None,
    ) -> CategoryImageResponse: ...
    async def clear_category_image(
        self,
        *,
        actor_user_id: UUID,
        category_id: UUID,
        request_id: str | None,
    ) -> None: ...
    async def list_media_library(
        self,
        *,
        page: int,
        limit: int,
        search: str | None,
        entity_type: str | None,
        image_role: str | None,
        rights_status: str | None,
        media_status: str | None,
    ) -> MediaLibraryListResponse: ...
    async def get_public_product_images(
        self,
        product_id: UUID,
        *,
        variant_id: UUID | None = None,
    ) -> PublicProductImagesDeliveryResponse: ...
    async def get_public_category_image(
        self,
        category_id: UUID,
    ) -> PublicCategoryImageDeliveryResponse: ...


class SupabaseCatalogueMediaRepository:
    """Private `catalogue-media` Storage + PostgreSQL audited RPC repository."""

    def __init__(self, admin_client: AsyncClient, *, signed_url_ttl: int = CATALOGUE_SIGNED_URL_TTL_SECONDS) -> None:
        self._client = admin_client
        self._ttl = signed_url_ttl

    async def _upload_derivatives(self, paths: CatalogueMediaPaths, media: ProcessedCatalogueMedia) -> list[str]:
        uploaded: list[str] = []
        bucket = self._client.storage.from_(CATALOGUE_MEDIA_BUCKET)
        items = (
            (paths.thumbnail_path, media.thumb_bytes),
            (paths.card_path, media.card_bytes),
            (paths.detail_path, media.detail_bytes),
            (paths.full_path, media.full_bytes),
        )
        try:
            for obj_path, data in items:
                await bucket.upload(
                    path=obj_path,
                    file=data,
                    file_options={"content-type": "image/webp", "upsert": "false"},
                )
                uploaded.append(obj_path)
        except Exception as exc:
            await self._cleanup_or_record_orphans(uploaded, reason="partial_upload_rollback")
            _logger.error("Catalogue Storage upload failed (%s)", type(exc).__name__)
            raise _err(status.HTTP_503_SERVICE_UNAVAILABLE, "CATALOGUE_STORAGE_UNAVAILABLE", "Catalogue media storage upload failed.") from exc
        return uploaded

    async def _cleanup_or_record_orphans(self, paths: list[str] | tuple[str, ...], *, reason: str) -> None:
        if not paths:
            return
        bucket = self._client.storage.from_(CATALOGUE_MEDIA_BUCKET)
        failed: list[str] = []
        try:
            await bucket.remove(list(paths))
        except Exception:
            failed = list(paths)
        for orphan_path in failed:
            _logger.warning("Orphaned catalogue media cleanup required (reason=%s, bucket=%s)", reason, CATALOGUE_MEDIA_BUCKET)
            try:
                await self._client.table("catalogue_media_orphan_objects").insert({
                    "bucket_name": CATALOGUE_MEDIA_BUCKET,
                    "object_path": orphan_path,
                    "reason": reason[:160],
                    "status": "pending",
                }).execute()
            except Exception as exc:
                _logger.error("Failed recording orphan ledger entry (%s)", type(exc).__name__)

    async def _sign_url(self, object_path: str | None) -> str | None:
        if not object_path:
            return None
        try:
            res = await self._client.storage.from_(CATALOGUE_MEDIA_BUCKET).create_signed_url(object_path, self._ttl)
            if isinstance(res, dict):
                return str(res.get("signedURL") or res.get("signedUrl") or "") or None
        except Exception as exc:
            _logger.warning("Failed signing catalogue media URL (%s)", type(exc).__name__)
        return None

    async def _to_admin_product_image(self, row: dict[str, Any]) -> AdminProductImageResponse:
        preview_url = await self._sign_url(row.get("storage_path"))
        thumb_url = await self._sign_url(row.get("thumbnail_path") or row.get("storage_path"))
        return AdminProductImageResponse(
            **{k: row.get(k) for k in AdminProductImageResponse.model_fields if k not in {"preview_url", "thumbnail_url", "expires_in"}},
            preview_url=preview_url,
            thumbnail_url=thumb_url,
            expires_in=self._ttl if (preview_url or thumb_url) else None,
        )

    @staticmethod
    def _is_cat_effectively_active(cid: str, cat_map: dict[str, dict[str, Any]]) -> bool:
        curr: str | None = cid
        seen: set[str] = set()
        while curr and curr in cat_map and curr not in seen:
            seen.add(curr)
            row = cat_map[curr]
            if not bool(row.get("is_active", False)):
                return False
            curr = str(row["parent_id"]) if row.get("parent_id") else None
        return bool(seen)

    async def list_product_images(self, product_id: UUID, *, variant_id: UUID | None = None) -> list[AdminProductImageResponse]:
        q = self._client.table("furniture_product_images").select("*").eq("product_id", str(product_id)).neq("media_status", "deleted")
        if variant_id is not None:
            q = q.eq("variant_id", str(variant_id))
        res = await q.order("sort_order").order("created_at").execute()
        rows = [r for r in (res.data or []) if isinstance(r, dict)]
        rows.sort(key=lambda r: (0 if r.get("image_role") == "primary" else 1, int(r.get("sort_order") or 0), str(r.get("id") or "")))
        return [await self._to_admin_product_image(r) for r in rows]

    async def get_product_image(self, product_id: UUID, image_id: UUID) -> AdminProductImageResponse:
        res = await self._client.table("furniture_product_images").select("*").eq("product_id", str(product_id)).eq("id", str(image_id)).execute()
        rows = [r for r in (res.data or []) if isinstance(r, dict)]
        if not rows:
            raise _err(status.HTTP_404_NOT_FOUND, "MEDIA_NOT_FOUND", "Product image was not found.")
        return await self._to_admin_product_image(rows[0])

    async def create_product_image(
        self,
        *,
        actor_user_id: UUID,
        product_id: UUID,
        variant_id: UUID | None,
        alt_text: str,
        image_role: str,
        processed: ProcessedCatalogueMedia,
        source_reference: str | None,
        source_attribution: str | None,
        license_reference: str | None,
        usage_restrictions: str | None,
        request_id: str | None,
    ) -> AdminProductImageResponse:
        media_id = uuid4()
        revision_id = uuid4()
        paths = build_product_media_paths(
            product_id=product_id, media_id=media_id, revision_id=revision_id, variant_id=variant_id
        )
        uploaded = await self._upload_derivatives(paths, processed)
        try:
            rpc = await self._client.rpc("admin_create_product_image", {
                "p_actor_user_id": str(actor_user_id),
                "p_product_id": str(product_id),
                "p_variant_id": str(variant_id) if variant_id else None,
                "p_media_id": str(media_id),
                "p_revision_id": str(revision_id),
                "p_storage_path": paths.full_path,
                "p_thumbnail_path": paths.thumbnail_path,
                "p_card_path": paths.card_path,
                "p_detail_path": paths.detail_path,
                "p_alt_text": alt_text,
                "p_image_role": image_role,
                "p_width": processed.width,
                "p_height": processed.height,
                "p_size_bytes": processed.size_bytes,
                "p_content_sha256": processed.content_sha256,
                "p_source_reference": source_reference,
                "p_source_attribution": source_attribution,
                "p_license_reference": license_reference,
                "p_usage_restrictions": usage_restrictions,
                "p_request_id": request_id,
            }).execute()
        except Exception as exc:
            await self._cleanup_or_record_orphans(uploaded, reason="db_commit_uncertain")
            raise _err(status.HTTP_503_SERVICE_UNAVAILABLE, "CATALOGUE_SERVICE_UNAVAILABLE", "Unable to persist uploaded image metadata.") from exc
        data = rpc.data if isinstance(rpc.data, dict) else {}
        if data.get("outcome") != "created":
            await self._cleanup_or_record_orphans(uploaded, reason="rpc_rejected")
            _map_media_outcome(str(data.get("outcome") or "error"), data.get("detail"))
        return await self._to_admin_product_image(data["image"])

    async def update_product_image(
        self,
        *,
        actor_user_id: UUID,
        product_id: UUID,
        image_id: UUID,
        payload: ProductImageUpdateRequest,
        request_id: str | None,
    ) -> AdminProductImageResponse:
        fs = payload.model_fields_set
        rpc = await self._client.rpc("admin_update_product_image", {
            "p_actor_user_id": str(actor_user_id),
            "p_product_id": str(product_id),
            "p_image_id": str(image_id),
            "p_expected_updated_at": payload.expected_updated_at.isoformat() if payload.expected_updated_at else None,
            "p_patch_alt_text": "alt_text" in fs, "p_alt_text": payload.alt_text,
            "p_patch_image_role": "image_role" in fs, "p_image_role": payload.image_role,
            "p_patch_variant_id": "variant_id" in fs, "p_variant_id": str(payload.variant_id) if payload.variant_id else None,
            "p_patch_source_reference": "source_reference" in fs, "p_source_reference": payload.source_reference,
            "p_patch_source_attribution": "source_attribution" in fs, "p_source_attribution": payload.source_attribution,
            "p_patch_license_reference": "license_reference" in fs, "p_license_reference": payload.license_reference,
            "p_patch_usage_restrictions": "usage_restrictions" in fs, "p_usage_restrictions": payload.usage_restrictions,
            "p_patch_rights_status": "rights_status" in fs, "p_rights_status": payload.rights_status,
            "p_request_id": request_id,
        }).execute()
        data = rpc.data if isinstance(rpc.data, dict) else {}
        if data.get("outcome") != "updated":
            _map_media_outcome(str(data.get("outcome") or "error"), data.get("detail"))
        return await self._to_admin_product_image(data["image"])

    async def set_primary_product_image(self, *, actor_user_id: UUID, product_id: UUID, image_id: UUID, request_id: str | None) -> AdminProductImageResponse:
        rpc = await self._client.rpc("admin_set_primary_product_image", {
            "p_actor_user_id": str(actor_user_id),
            "p_product_id": str(product_id),
            "p_image_id": str(image_id),
            "p_request_id": request_id,
        }).execute()
        data = rpc.data if isinstance(rpc.data, dict) else {}
        if data.get("outcome") != "updated":
            _map_media_outcome(str(data.get("outcome") or "error"))
        return await self._to_admin_product_image(data["image"])

    async def reorder_product_images(self, *, actor_user_id: UUID, product_id: UUID, payload: ProductImageReorderRequest, request_id: str | None) -> int:
        rpc = await self._client.rpc("admin_reorder_product_images", {
            "p_actor_user_id": str(actor_user_id),
            "p_product_id": str(product_id),
            "p_variant_id": str(payload.variant_id) if payload.variant_id else None,
            "p_ordered_ids": [str(i) for i in payload.ordered_ids],
            "p_request_id": request_id,
        }).execute()
        data = rpc.data if isinstance(rpc.data, dict) else {}
        if data.get("outcome") != "reordered":
            _map_media_outcome(str(data.get("outcome") or "error"))
        return int(data.get("reordered_count") or 0)

    async def replace_product_image(
        self,
        *,
        actor_user_id: UUID,
        product_id: UUID,
        image_id: UUID,
        expected_updated_at: str | None,
        processed: ProcessedCatalogueMedia,
        request_id: str | None,
    ) -> AdminProductImageResponse:
        existing = await self.get_product_image(product_id, image_id)
        new_rev = uuid4()
        paths = build_product_media_paths(
            product_id=product_id, media_id=image_id, revision_id=new_rev, variant_id=existing.variant_id
        )
        uploaded = await self._upload_derivatives(paths, processed)
        try:
            rpc = await self._client.rpc("admin_replace_product_image", {
                "p_actor_user_id": str(actor_user_id),
                "p_product_id": str(product_id),
                "p_image_id": str(image_id),
                "p_expected_updated_at": expected_updated_at,
                "p_new_revision_id": str(new_rev),
                "p_storage_path": paths.full_path,
                "p_thumbnail_path": paths.thumbnail_path,
                "p_card_path": paths.card_path,
                "p_detail_path": paths.detail_path,
                "p_width": processed.width,
                "p_height": processed.height,
                "p_size_bytes": processed.size_bytes,
                "p_content_sha256": processed.content_sha256,
                "p_request_id": request_id,
            }).execute()
        except Exception as exc:
            await self._cleanup_or_record_orphans(uploaded, reason="replace_db_uncertain")
            raise _err(status.HTTP_503_SERVICE_UNAVAILABLE, "CATALOGUE_SERVICE_UNAVAILABLE", "Unable to commit image replacement.") from exc
        data = rpc.data if isinstance(rpc.data, dict) else {}
        if data.get("outcome") != "replaced":
            await self._cleanup_or_record_orphans(uploaded, reason="replace_rejected")
            _map_media_outcome(str(data.get("outcome") or "error"))
        superseded = [str(p) for p in (data.get("superseded_paths") or []) if p]
        await self._cleanup_or_record_orphans(superseded, reason="superseded_after_replace")
        return await self._to_admin_product_image(data["image"])

    async def delete_product_image(self, *, actor_user_id: UUID, product_id: UUID, image_id: UUID, request_id: str | None) -> None:
        rpc = await self._client.rpc("admin_delete_product_image", {
            "p_actor_user_id": str(actor_user_id),
            "p_product_id": str(product_id),
            "p_image_id": str(image_id),
            "p_request_id": request_id,
        }).execute()
        data = rpc.data if isinstance(rpc.data, dict) else {}
        if data.get("outcome") != "deleted":
            _map_media_outcome(str(data.get("outcome") or "error"))
        removed = [str(p) for p in (data.get("removed_paths") or []) if p]
        await self._cleanup_or_record_orphans(removed, reason="deleted_product_image")

    async def _to_cat_image(self, row: dict[str, Any]) -> CategoryImageResponse:
        img_path = row.get("image_path")
        preview_url = await self._sign_url(img_path)
        thumb_url = await self._sign_url(row.get("image_thumbnail_path") or img_path)
        return CategoryImageResponse(
            category_id=UUID(str(row["id"])),
            has_image=bool(img_path),
            media_id=UUID(str(row["image_media_id"])) if row.get("image_media_id") else None,
            revision_id=UUID(str(row["image_revision_id"])) if row.get("image_revision_id") else None,
            image_path=img_path,
            thumbnail_path=row.get("image_thumbnail_path"),
            alt_text=row.get("image_alt_text"),
            width=row.get("image_width"),
            height=row.get("image_height"),
            size_bytes=row.get("image_size_bytes"),
            content_type=row.get("image_content_type"),
            content_sha256=row.get("image_sha256"),
            rights_status=row.get("image_rights_status") or "pending_verification",
            source_reference=row.get("image_source_reference"),
            source_attribution=row.get("image_source_attribution"),
            license_reference=row.get("image_license_reference"),
            usage_restrictions=row.get("image_usage_restrictions"),
            is_public_eligible=bool(row.get("image_is_public_eligible", False)),
            media_status=row.get("image_media_status") or "unavailable",
            preview_url=preview_url,
            thumbnail_url=thumb_url,
            expires_in=self._ttl if (preview_url or thumb_url) else None,
            updated_at=row.get("updated_at"),
        )

    async def get_category_image(self, category_id: UUID) -> CategoryImageResponse:
        res = await self._client.table("furniture_categories").select("*").eq("id", str(category_id)).execute()
        rows = [r for r in (res.data or []) if isinstance(r, dict)]
        if not rows:
            raise _err(status.HTTP_404_NOT_FOUND, "CATEGORY_NOT_FOUND", "Category was not found.")
        return await self._to_cat_image(rows[0])

    async def set_category_image(
        self,
        *,
        actor_user_id: UUID,
        category_id: UUID,
        alt_text: str,
        processed: ProcessedCatalogueMedia,
        source_reference: str | None,
        source_attribution: str | None,
        license_reference: str | None,
        usage_restrictions: str | None,
        request_id: str | None,
    ) -> CategoryImageResponse:
        media_id = uuid4()
        rev_id = uuid4()
        paths = build_category_media_paths(category_id=category_id, media_id=media_id, revision_id=rev_id)
        uploaded = await self._upload_derivatives(paths, processed)
        try:
            rpc = await self._client.rpc("admin_set_category_image", {
                "p_actor_user_id": str(actor_user_id),
                "p_category_id": str(category_id),
                "p_media_id": str(media_id),
                "p_revision_id": str(rev_id),
                "p_image_path": paths.full_path,
                "p_thumbnail_path": paths.thumbnail_path,
                "p_card_path": paths.card_path,
                "p_detail_path": paths.detail_path,
                "p_alt_text": alt_text,
                "p_width": processed.width,
                "p_height": processed.height,
                "p_size_bytes": processed.size_bytes,
                "p_sha256": processed.content_sha256,
                "p_source_reference": source_reference,
                "p_source_attribution": source_attribution,
                "p_license_reference": license_reference,
                "p_usage_restrictions": usage_restrictions,
                "p_request_id": request_id,
            }).execute()
        except Exception as exc:
            await self._cleanup_or_record_orphans(uploaded, reason="category_db_uncertain")
            raise _err(status.HTTP_503_SERVICE_UNAVAILABLE, "CATALOGUE_SERVICE_UNAVAILABLE", "Unable to persist category image metadata.") from exc
        data = rpc.data if isinstance(rpc.data, dict) else {}
        if data.get("outcome") != "updated":
            await self._cleanup_or_record_orphans(uploaded, reason="category_rpc_rejected")
            _map_media_outcome(str(data.get("outcome") or "error"))
        superseded = [str(p) for p in (data.get("superseded_paths") or []) if p]
        await self._cleanup_or_record_orphans(superseded, reason="category_superseded")
        return await self._to_cat_image(data["category"])

    async def clear_category_image(self, *, actor_user_id: UUID, category_id: UUID, request_id: str | None) -> None:
        rpc = await self._client.rpc("admin_clear_category_image", {
            "p_actor_user_id": str(actor_user_id),
            "p_category_id": str(category_id),
            "p_request_id": request_id,
        }).execute()
        data = rpc.data if isinstance(rpc.data, dict) else {}
        if data.get("outcome") != "cleared":
            _map_media_outcome(str(data.get("outcome") or "error"))
        removed = [str(p) for p in (data.get("removed_paths") or []) if p]
        await self._cleanup_or_record_orphans(removed, reason="category_image_cleared")

    async def list_media_library(
        self,
        *,
        page: int,
        limit: int,
        search: str | None,
        entity_type: str | None,
        image_role: str | None,
        rights_status: str | None,
        media_status: str | None,
    ) -> MediaLibraryListResponse:
        prods = await self._client.table("furniture_products").select("id, name").execute()
        prod_names = {str(r["id"]): str(r["name"]) for r in (prods.data or []) if isinstance(r, dict)}
        p_imgs = await self._client.table("furniture_product_images").select("*").execute()
        cats = await self._client.table("furniture_categories").select("*").execute()

        entries: list[tuple[dict[str, Any], str, str]] = []
        if entity_type in (None, "product"):
            for r in (p_imgs.data or []):
                if isinstance(r, dict):
                    entries.append((r, "product", prod_names.get(str(r.get("product_id")), "Unknown")))
        if entity_type in (None, "category"):
            for c in (cats.data or []):
                if isinstance(c, dict) and c.get("image_path"):
                    entries.append((c, "category", str(c.get("name") or "Unknown")))

        q = search.strip().lower() if search and search.strip() else None
        filtered: list[tuple[dict[str, Any], str, str]] = []
        for r, etype, ename in entries:
            rs = str(r.get("rights_status") if etype == "product" else (r.get("image_rights_status") or "pending_verification"))
            ms = str(r.get("media_status") if etype == "product" else (r.get("image_media_status") or "unavailable"))
            role = str(r.get("image_role")) if etype == "product" else None
            if rights_status and rs != rights_status:
                continue
            if media_status and ms != media_status:
                continue
            if image_role and role != image_role:
                continue
            if q and q not in ename.lower():
                continue
            filtered.append((r, etype, ename))

        filtered.sort(key=lambda x: str(x[0].get("updated_at") or ""), reverse=True)
        total = len(filtered)
        total_pages = math.ceil(total / limit) if total > 0 else 0
        offset = (page - 1) * limit
        page_slice = filtered[offset : offset + limit]

        items: list[MediaLibraryItemResponse] = []
        for r, etype, ename in page_slice:
            if etype == "product":
                turl = await self._sign_url(r.get("thumbnail_path") or r.get("storage_path"))
                purl = await self._sign_url(r.get("storage_path"))
                items.append(MediaLibraryItemResponse(
                    id=UUID(str(r["id"])),
                    entity_type="product",
                    entity_id=UUID(str(r["product_id"])),
                    entity_name=ename,
                    product_id=UUID(str(r["product_id"])),
                    variant_id=UUID(str(r["variant_id"])) if r.get("variant_id") else None,
                    image_role=r.get("image_role"),
                    alt_text=r.get("alt_text"),
                    width=r.get("width"),
                    height=r.get("height"),
                    size_bytes=r.get("size_bytes"),
                    rights_status=r["rights_status"],
                    is_public_eligible=bool(r.get("is_public_eligible", False)),
                    media_status=r.get("media_status") or "ready",
                    thumbnail_url=turl,
                    preview_url=purl,
                    expires_in=self._ttl if (turl or purl) else None,
                    updated_at=r["updated_at"],
                ))
            else:
                turl = await self._sign_url(r.get("image_thumbnail_path") or r.get("image_path"))
                purl = await self._sign_url(r.get("image_path"))
                items.append(MediaLibraryItemResponse(
                    id=UUID(str(r.get("image_media_id") or r["id"])),
                    entity_type="category",
                    entity_id=UUID(str(r["id"])),
                    entity_name=ename,
                    product_id=None,
                    variant_id=None,
                    image_role=None,
                    alt_text=r.get("image_alt_text"),
                    width=r.get("image_width"),
                    height=r.get("image_height"),
                    size_bytes=r.get("image_size_bytes"),
                    rights_status=r.get("image_rights_status") or "pending_verification",
                    is_public_eligible=bool(r.get("image_is_public_eligible", False)),
                    media_status=r.get("image_media_status") or "unavailable",
                    thumbnail_url=turl,
                    preview_url=purl,
                    expires_in=self._ttl if (turl or purl) else None,
                    updated_at=r["updated_at"],
                ))
        return MediaLibraryListResponse(items=items, total=total, page=page, limit=limit, total_pages=total_pages)

    async def get_public_product_images(self, product_id: UUID, *, variant_id: UUID | None = None) -> PublicProductImagesDeliveryResponse:
        prods = await self._client.table("furniture_products").select("id, category_id, publication_status").eq("id", str(product_id)).execute()
        if not prods.data or prods.data[0].get("publication_status") != "published":
            raise _err(status.HTTP_404_NOT_FOUND, "PRODUCT_NOT_AVAILABLE", "Product media is not publicly available.")
        cats = await self._client.table("furniture_categories").select("id, parent_id, is_active").execute()
        cat_map = {str(r["id"]): r for r in (cats.data or []) if isinstance(r, dict)}
        if not self._is_cat_effectively_active(str(prods.data[0]["category_id"]), cat_map):
            raise _err(status.HTTP_404_NOT_FOUND, "PRODUCT_NOT_AVAILABLE", "Product media is not publicly available.")

        imgs_res = await self._client.table("furniture_product_images").select("*").eq("product_id", str(product_id)).eq("is_public_eligible", True).eq("media_status", "ready").execute()
        eligible = [
            r for r in (imgs_res.data or [])
            if isinstance(r, dict) and r.get("rights_status") in APPROVAL_RIGHTS_STATUSES
        ]

        fallback_notice: str | None = None
        if variant_id is not None:
            v_res = await self._client.table("furniture_product_variants").select("id, is_active").eq("id", str(variant_id)).eq("product_id", str(product_id)).execute()
            if not v_res.data or not bool(v_res.data[0].get("is_active", False)):
                raise _err(status.HTTP_404_NOT_FOUND, "VARIANT_NOT_AVAILABLE", "Variant media is not publicly available.")
            variant_imgs = [r for r in eligible if str(r.get("variant_id") or "") == str(variant_id)]
            if variant_imgs:
                selected = variant_imgs
            else:
                # Documented fallback: show canonical product images ONLY with an explicit notice.
                selected = [r for r in eligible if r.get("variant_id") is None]
                if selected:
                    fallback_notice = "Showing canonical product images; dedicated images for this variant are not available and finish/color may differ."
        else:
            selected = [r for r in eligible if r.get("variant_id") is None]

        selected.sort(key=lambda r: (0 if r.get("image_role") == "primary" else 1, int(r.get("sort_order") or 0), str(r.get("id") or "")))
        items: list[PublicProductImageDeliveryItem] = []
        for r in selected:
            full_url = await self._sign_url(r.get("storage_path"))
            if not full_url:
                continue
            items.append(PublicProductImageDeliveryItem(
                id=UUID(str(r["id"])),
                product_id=product_id,
                variant_id=UUID(str(r["variant_id"])) if r.get("variant_id") else None,
                alt_text=str(r["alt_text"]),
                image_role=r["image_role"],
                sort_order=int(r.get("sort_order") or 0),
                width=r.get("width"),
                height=r.get("height"),
                thumbnail_url=await self._sign_url(r.get("thumbnail_path")),
                card_url=await self._sign_url(r.get("card_path")),
                detail_url=await self._sign_url(r.get("detail_path")),
                full_url=full_url,
                expires_in=self._ttl,
            ))
        return PublicProductImagesDeliveryResponse(product_id=product_id, items=items, fallback_notice=fallback_notice)

    async def get_public_category_image(self, category_id: UUID) -> PublicCategoryImageDeliveryResponse:
        cats = await self._client.table("furniture_categories").select("*").execute()
        cat_map = {str(r["id"]): r for r in (cats.data or []) if isinstance(r, dict)}
        row = cat_map.get(str(category_id))
        if not row or not self._is_cat_effectively_active(str(category_id), cat_map):
            raise _err(status.HTTP_404_NOT_FOUND, "CATEGORY_IMAGE_NOT_AVAILABLE", "Category image is not publicly available.")
        if (
            not row.get("image_path")
            or not bool(row.get("image_is_public_eligible", False))
            or row.get("image_media_status") != "ready"
            or row.get("image_rights_status") not in APPROVAL_RIGHTS_STATUSES
        ):
            raise _err(status.HTTP_404_NOT_FOUND, "CATEGORY_IMAGE_NOT_AVAILABLE", "Category image is not publicly available.")
        full_url = await self._sign_url(row.get("image_path"))
        if not full_url:
            raise _err(status.HTTP_404_NOT_FOUND, "CATEGORY_IMAGE_NOT_AVAILABLE", "Category image is temporarily unavailable.")
        return PublicCategoryImageDeliveryResponse(
            category_id=category_id,
            alt_text=str(row.get("image_alt_text") or row.get("name") or "Category image"),
            width=row.get("image_width"),
            height=row.get("image_height"),
            thumbnail_url=await self._sign_url(row.get("image_thumbnail_path")),
            card_url=await self._sign_url(row.get("image_card_path")),
            full_url=full_url,
            expires_in=self._ttl,
        )
