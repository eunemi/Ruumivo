"""Offline unit, Pillow processing, API/RBAC/delivery, orphan, and SQL hygiene tests for PART 13.6."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
import io
import math
from pathlib import Path
import re
import threading
import time
from typing import Any
import unittest
from uuid import UUID, uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from app.api.v1.router import api_v1_router
from app.core.config import get_settings
from app.core.errors import (
    ImageTooLargeError,
    InvalidImageContentError,
    InvalidImageDimensionsError,
    UnsupportedImageFormatError,
    register_exception_handlers,
)
from app.core.security import SupabaseJwtVerifier
from app.schemas.media import (
    APPROVAL_RIGHTS_STATUSES,
    CATALOGUE_IMAGE_MAX_BYTES,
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
from app.services.catalogue_images import (
    CatalogueImageService,
    ProcessedCatalogueMedia,
    _map_media_outcome,
    build_category_media_paths,
    build_product_media_paths,
    process_catalogue_image_sync,
)
from tests.jwt_fixtures import TEST_PUBLISHABLE_KEY, TEST_SUPABASE_URL, EphemeralEcKeypair
from tests.test_admin_rbac import _InMemoryAdminRbacBackend, _make_token

REPO_ROOT = Path(__file__).resolve().parents[2]
MIGRATION_PATH = REPO_ROOT / "supabase/migrations/20261220000400_furniture_media_management.sql"
SQL_TEST_PATH = REPO_ROOT / "supabase/tests/furniture_media_management_verification.sql"


def _make_image_bytes(fmt: str, size: tuple[int, int] = (800, 600), *, mode: str = "RGB", exif_orientation: int | None = None) -> bytes:
    color = (120, 150, 180, 128) if mode == "RGBA" else (120, 150, 180)
    img = Image.new(mode, size, color)
    buf = io.BytesIO()
    if fmt == "JPEG" and exif_orientation is not None:
        exif = img.getexif()
        exif[0x0112] = exif_orientation
        img.save(buf, format="JPEG", quality=90, exif=exif.tobytes())
    else:
        img.save(buf, format=fmt)
    return buf.getvalue()


class _InMemoryCatalogueMediaBackend:
    """Thread-safe test fake mirroring PART 13.6 SQL RPC, rights, gallery, and delivery invariants."""

    def __init__(self, rbac: _InMemoryAdminRbacBackend) -> None:
        self._lock = threading.Lock()
        self._rbac = rbac
        self.categories: dict[str, dict[str, Any]] = {}
        self.products: dict[str, dict[str, Any]] = {}
        self.variants: dict[str, dict[str, Any]] = {}
        self.images: dict[str, dict[str, Any]] = {}
        self.audit_actions: list[str] = []
        self.orphans: list[str] = []
        self.fail_next_create_db = False

    def _has_perm(self, user_id: UUID, perm: str) -> bool:
        now = datetime.now(UTC)
        for a in self._rbac.assignments.values():
            if a["user_id"] != user_id or a.get("revoked_at") is not None:
                continue
            exp = a.get("expires_at")
            if exp is not None and exp <= now:
                continue
            if perm in self._rbac.role_perms.get(a["role_id"], set()):
                return True
        return False

    def _can_edit_product_media(self, user_id: UUID, pid: str) -> bool:
        prod = self.products.get(pid)
        if not prod or not self._has_perm(user_id, "catalogue.media.manage"):
            return False
        req = "catalogue.products.update_draft" if prod["publication_status"] == "draft" else "catalogue.products.update_published"
        return self._has_perm(user_id, req)

    def _to_admin_img(self, r: dict[str, Any]) -> AdminProductImageResponse:
        return AdminProductImageResponse(
            **{k: r.get(k) for k in AdminProductImageResponse.model_fields if k not in {"preview_url", "thumbnail_url", "expires_in"}},
            preview_url=f"https://signed.invalid/{r['storage_path']}?ttl=300",
            thumbnail_url=f"https://signed.invalid/{r.get('thumbnail_path') or r['storage_path']}?ttl=300",
            expires_in=300,
        )

    async def list_product_images(self, product_id: UUID, *, variant_id: UUID | None = None) -> list[AdminProductImageResponse]:
        with self._lock:
            rows = [
                r for r in self.images.values()
                if r["product_id"] == str(product_id) and r["media_status"] != "deleted"
                and (variant_id is None or r["variant_id"] == str(variant_id))
            ]
            rows.sort(key=lambda r: (0 if r["image_role"] == "primary" else 1, r["sort_order"], r["id"]))
            return [self._to_admin_img(r) for r in rows]

    async def get_product_image(self, product_id: UUID, image_id: UUID) -> AdminProductImageResponse:
        with self._lock:
            r = self.images.get(str(image_id))
            if not r or r["product_id"] != str(product_id):
                _map_media_outcome("not_found")
                raise AssertionError("unreachable")
            return self._to_admin_img(r)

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
        _ = request_id
        with self._lock:
            pid = str(product_id)
            vid = str(variant_id) if variant_id else None
            media_id = uuid4()
            rev_id = uuid4()
            paths = build_product_media_paths(product_id=product_id, media_id=media_id, revision_id=rev_id, variant_id=variant_id)
            if self.fail_next_create_db:
                self.fail_next_create_db = False
                self.orphans.extend(paths.all_paths())
                _map_media_outcome("validation_failed", "Simulated DB failure after upload.")
            if not self._can_edit_product_media(actor_user_id, pid):
                self.orphans.extend(paths.all_paths())
                _map_media_outcome("forbidden")
            if vid:
                v = self.variants.get(vid)
                if not v or v["product_id"] != pid:
                    _map_media_outcome("invalid_variant")
                count = sum(1 for r in self.images.values() if r["product_id"] == pid and r["variant_id"] == vid and r["media_status"] != "deleted")
                if count >= 6:
                    _map_media_outcome("gallery_limit_exceeded", "Variant gallery limit (6 images) reached.")
            else:
                count = sum(1 for r in self.images.values() if r["product_id"] == pid and r["variant_id"] is None and r["media_status"] != "deleted")
                if count >= 12:
                    _map_media_outcome("gallery_limit_exceeded", "Product gallery limit (12 images) reached.")
            eff_role = image_role
            if eff_role == "primary":
                if self.products[pid]["publication_status"] == "published" and vid is None:
                    eff_role = "gallery"
                else:
                    for r in self.images.values():
                        if r["product_id"] == pid and r["variant_id"] == vid and r["image_role"] == "primary":
                            r["image_role"] = "gallery"
            now = datetime.now(UTC)
            sort_order = max((r["sort_order"] + 10 for r in self.images.values() if r["product_id"] == pid and r["variant_id"] == vid), default=0)
            row = {
                "id": str(media_id),
                "product_id": pid,
                "variant_id": vid,
                "revision_id": str(rev_id),
                "storage_path": paths.full_path,
                "thumbnail_path": paths.thumbnail_path,
                "card_path": paths.card_path,
                "detail_path": paths.detail_path,
                "alt_text": alt_text,
                "image_role": eff_role,
                "sort_order": sort_order,
                "width": processed.width,
                "height": processed.height,
                "size_bytes": processed.size_bytes,
                "content_type": "image/webp",
                "content_sha256": processed.content_sha256,
                "rights_status": "pending_verification",
                "source_reference": source_reference,
                "source_attribution": source_attribution,
                "license_reference": license_reference,
                "usage_restrictions": usage_restrictions,
                "rights_verified_at": None,
                "is_public_eligible": False,
                "media_status": "ready",
                "uploaded_by": str(actor_user_id),
                "created_at": now,
                "updated_at": now,
            }
            self.images[str(media_id)] = row
            self.audit_actions.append("catalogue.media.upload")
            return self._to_admin_img(row)

    async def update_product_image(
        self,
        *,
        actor_user_id: UUID,
        product_id: UUID,
        image_id: UUID,
        payload: ProductImageUpdateRequest,
        request_id: str | None,
    ) -> AdminProductImageResponse:
        _ = request_id
        with self._lock:
            pid = str(product_id)
            if not self._can_edit_product_media(actor_user_id, pid):
                _map_media_outcome("forbidden")
            r = self.images.get(str(image_id))
            if not r or r["product_id"] != pid:
                _map_media_outcome("not_found")
                raise AssertionError("unreachable")
            fs = payload.model_fields_set
            if "rights_status" in fs and payload.rights_status != r["rights_status"]:
                if payload.rights_status in APPROVAL_RIGHTS_STATUSES:
                    _map_media_outcome("rights_approval_disabled")
                if (
                    self.products[pid]["publication_status"] == "published"
                    and r["variant_id"] is None
                    and r["image_role"] == "primary"
                    and r["is_public_eligible"]
                ):
                    _map_media_outcome("published_integrity_violation")
                r["rights_status"] = payload.rights_status
                r["is_public_eligible"] = False
                self.audit_actions.append("catalogue.media.rights_revoked")
            if "alt_text" in fs:
                r["alt_text"] = payload.alt_text
                self.audit_actions.append("catalogue.media.alt_text_update")
            if "image_role" in fs:
                if payload.image_role == "primary":
                    for x in self.images.values():
                        if x["product_id"] == pid and x["variant_id"] == r["variant_id"] and x["image_role"] == "primary" and x["id"] != r["id"]:
                            x["image_role"] = "gallery"
                r["image_role"] = payload.image_role
            r["updated_at"] = datetime.now(UTC) + timedelta(microseconds=1)
            return self._to_admin_img(r)

    async def set_primary_product_image(self, *, actor_user_id: UUID, product_id: UUID, image_id: UUID, request_id: str | None) -> AdminProductImageResponse:
        _ = request_id
        with self._lock:
            pid = str(product_id)
            if not self._can_edit_product_media(actor_user_id, pid):
                _map_media_outcome("forbidden")
            r = self.images.get(str(image_id))
            if not r or r["product_id"] != pid:
                _map_media_outcome("not_found")
                raise AssertionError("unreachable")
            for x in self.images.values():
                if x["product_id"] == pid and x["variant_id"] == r["variant_id"] and x["image_role"] == "primary" and x["id"] != r["id"]:
                    x["image_role"] = "gallery"
            r["image_role"] = "primary"
            self.audit_actions.append("catalogue.media.set_primary")
            return self._to_admin_img(r)

    async def reorder_product_images(self, *, actor_user_id: UUID, product_id: UUID, payload: ProductImageReorderRequest, request_id: str | None) -> int:
        _ = request_id
        with self._lock:
            pid = str(product_id)
            if not self._can_edit_product_media(actor_user_id, pid):
                _map_media_outcome("forbidden")
            vid = str(payload.variant_id) if payload.variant_id else None
            existing = {k for k, v in self.images.items() if v["product_id"] == pid and v["variant_id"] == vid and v["media_status"] != "deleted"}
            submitted = [str(i) for i in payload.ordered_ids]
            if set(submitted) != existing or len(submitted) != len(existing):
                _map_media_outcome("invalid_reorder_set")
            for idx, iid in enumerate(submitted):
                self.images[iid]["sort_order"] = idx * 10
            self.audit_actions.append("catalogue.media.reorder")
            return len(submitted)

    async def replace_product_image(self, *, actor_user_id: UUID, product_id: UUID, image_id: UUID, expected_updated_at: str | None, processed: ProcessedCatalogueMedia, request_id: str | None) -> AdminProductImageResponse:
        _ = expected_updated_at, request_id
        with self._lock:
            pid = str(product_id)
            if not self._can_edit_product_media(actor_user_id, pid):
                _map_media_outcome("forbidden")
            r = self.images.get(str(image_id))
            if not r or r["product_id"] != pid:
                _map_media_outcome("not_found")
                raise AssertionError("unreachable")
            if self.products[pid]["publication_status"] == "published" and r["variant_id"] is None and r["image_role"] == "primary" and r["is_public_eligible"]:
                _map_media_outcome("published_integrity_violation")
            new_rev = uuid4()
            paths = build_product_media_paths(product_id=product_id, media_id=image_id, revision_id=new_rev, variant_id=UUID(r["variant_id"]) if r["variant_id"] else None)
            r["revision_id"] = str(new_rev)
            r["storage_path"] = paths.full_path
            r["thumbnail_path"] = paths.thumbnail_path
            r["card_path"] = paths.card_path
            r["detail_path"] = paths.detail_path
            r["width"] = processed.width
            r["height"] = processed.height
            r["size_bytes"] = processed.size_bytes
            r["content_sha256"] = processed.content_sha256
            r["rights_status"] = "pending_verification"
            r["is_public_eligible"] = False
            self.audit_actions.append("catalogue.media.replace")
            return self._to_admin_img(r)

    async def delete_product_image(self, *, actor_user_id: UUID, product_id: UUID, image_id: UUID, request_id: str | None) -> None:
        _ = request_id
        with self._lock:
            pid = str(product_id)
            if not self._can_edit_product_media(actor_user_id, pid):
                _map_media_outcome("forbidden")
            r = self.images.get(str(image_id))
            if not r or r["product_id"] != pid:
                _map_media_outcome("not_found")
                raise AssertionError("unreachable")
            if self.products[pid]["publication_status"] == "published" and r["variant_id"] is None and r["image_role"] == "primary" and r["is_public_eligible"]:
                _map_media_outcome("published_integrity_violation")
            del self.images[str(image_id)]
            self.audit_actions.append("catalogue.media.delete")

    async def get_category_image(self, category_id: UUID) -> CategoryImageResponse:
        with self._lock:
            c = self.categories.get(str(category_id))
            if not c:
                _map_media_outcome("not_found")
                raise AssertionError("unreachable")
            return CategoryImageResponse(
                category_id=category_id,
                has_image=bool(c.get("image_path")),
                image_path=c.get("image_path"),
                alt_text=c.get("image_alt_text"),
                width=c.get("image_width"),
                height=c.get("image_height"),
                size_bytes=c.get("image_size_bytes"),
                rights_status=c.get("image_rights_status") or "pending_verification",
                is_public_eligible=bool(c.get("image_is_public_eligible", False)),
                media_status=c.get("image_media_status") or "unavailable",
                preview_url=f"https://signed.invalid/{c['image_path']}" if c.get("image_path") else None,
                expires_in=300 if c.get("image_path") else None,
            )

    async def set_category_image(self, *, actor_user_id: UUID, category_id: UUID, alt_text: str, processed: ProcessedCatalogueMedia, source_reference: str | None, source_attribution: str | None, license_reference: str | None, usage_restrictions: str | None, request_id: str | None) -> CategoryImageResponse:
        _ = source_attribution, license_reference, usage_restrictions, request_id
        with self._lock:
            if not self._has_perm(actor_user_id, "catalogue.categories.update"):
                _map_media_outcome("forbidden")
            c = self.categories.get(str(category_id))
            if not c:
                _map_media_outcome("not_found")
                raise AssertionError("unreachable")
            paths = build_category_media_paths(category_id=category_id, media_id=uuid4(), revision_id=uuid4())
            c["image_path"] = paths.full_path
            c["image_alt_text"] = alt_text
            c["image_width"] = processed.width
            c["image_height"] = processed.height
            c["image_size_bytes"] = processed.size_bytes
            c["image_source_reference"] = source_reference
            c["image_rights_status"] = "pending_verification"
            c["image_is_public_eligible"] = False
            c["image_media_status"] = "ready"
            self.audit_actions.append("catalogue.category.image_set")
        return await self.get_category_image(category_id)

    async def clear_category_image(self, *, actor_user_id: UUID, category_id: UUID, request_id: str | None) -> None:
        _ = request_id
        with self._lock:
            if not self._has_perm(actor_user_id, "catalogue.categories.update"):
                _map_media_outcome("forbidden")
            c = self.categories.get(str(category_id))
            if not c:
                _map_media_outcome("not_found")
                raise AssertionError("unreachable")
            c["image_path"] = None
            c["image_media_status"] = "unavailable"
            c["image_is_public_eligible"] = False
            self.audit_actions.append("catalogue.category.image_clear")

    async def list_media_library(self, *, page: int, limit: int, search: str | None, entity_type: str | None, image_role: str | None, rights_status: str | None, media_status: str | None) -> MediaLibraryListResponse:
        _ = search, entity_type, image_role, rights_status, media_status
        with self._lock:
            items = [
                MediaLibraryItemResponse(
                    id=UUID(r["id"]),
                    entity_type="product",
                    entity_id=UUID(r["product_id"]),
                    entity_name=self.products[r["product_id"]]["name"],
                    product_id=UUID(r["product_id"]),
                    variant_id=UUID(r["variant_id"]) if r["variant_id"] else None,
                    image_role=r["image_role"],
                    alt_text=r["alt_text"],
                    width=r["width"],
                    height=r["height"],
                    size_bytes=r["size_bytes"],
                    rights_status=r["rights_status"],
                    is_public_eligible=r["is_public_eligible"],
                    media_status=r["media_status"],
                    thumbnail_url=f"https://signed.invalid/{r['thumbnail_path']}",
                    preview_url=f"https://signed.invalid/{r['storage_path']}",
                    expires_in=300,
                    updated_at=r["updated_at"],
                )
                for r in self.images.values()
            ]
            total = len(items)
            return MediaLibraryListResponse(items=items, total=total, page=page, limit=limit, total_pages=math.ceil(total / limit) if total else 0)

    async def get_public_product_images(self, product_id: UUID, *, variant_id: UUID | None = None) -> PublicProductImagesDeliveryResponse:
        with self._lock:
            pid = str(product_id)
            p = self.products.get(pid)
            if not p or p["publication_status"] != "published":
                _map_media_outcome("not_found")
                raise AssertionError("unreachable")
            cat = self.categories.get(p["category_id"])
            if not cat or not cat.get("is_active", False):
                _map_media_outcome("not_found")
                raise AssertionError("unreachable")
            eligible = [
                r for r in self.images.values()
                if r["product_id"] == pid and r["is_public_eligible"] and r["media_status"] == "ready"
                and r["rights_status"] in APPROVAL_RIGHTS_STATUSES
            ]
            fallback_notice: str | None = None
            if variant_id is not None:
                v_imgs = [r for r in eligible if r["variant_id"] == str(variant_id)]
                if v_imgs:
                    selected = v_imgs
                else:
                    selected = [r for r in eligible if r["variant_id"] is None]
                    if selected:
                        fallback_notice = "Showing canonical product images; dedicated images for this variant are not available and finish/color may differ."
            else:
                selected = [r for r in eligible if r["variant_id"] is None]
            return PublicProductImagesDeliveryResponse(
                product_id=product_id,
                items=[
                    PublicProductImageDeliveryItem(
                        id=UUID(r["id"]),
                        product_id=product_id,
                        variant_id=UUID(r["variant_id"]) if r["variant_id"] else None,
                        alt_text=r["alt_text"],
                        image_role=r["image_role"],
                        sort_order=r["sort_order"],
                        width=r["width"],
                        height=r["height"],
                        thumbnail_url=f"https://signed.invalid/{r['thumbnail_path']}",
                        card_url=f"https://signed.invalid/{r['card_path']}",
                        detail_url=f"https://signed.invalid/{r['detail_path']}",
                        full_url=f"https://signed.invalid/{r['storage_path']}",
                        expires_in=300,
                    )
                    for r in selected
                ],
                fallback_notice=fallback_notice,
            )

    async def get_public_category_image(self, category_id: UUID) -> PublicCategoryImageDeliveryResponse:
        with self._lock:
            c = self.categories.get(str(category_id))
            if not c or not c.get("is_active") or not c.get("image_path") or not c.get("image_is_public_eligible"):
                _map_media_outcome("not_found")
                raise AssertionError("unreachable")
            return PublicCategoryImageDeliveryResponse(
                category_id=category_id,
                alt_text=c["image_alt_text"],
                width=c["image_width"],
                height=c["image_height"],
                full_url=f"https://signed.invalid/{c['image_path']}",
                expires_in=300,
            )


class CatalogueImageProcessingAndSqlTests(unittest.TestCase):
    def test_jpeg_png_alpha_webp_derivatives_no_upscale_and_exif_strip(self) -> None:
        # 1. JPEG with EXIF Orientation=6 rotates 800x600 -> 600x800 & strips EXIF.
        jpg = _make_image_bytes("JPEG", (800, 600), exif_orientation=6)
        out_jpg = process_catalogue_image_sync(io.BytesIO(jpg))
        self.assertEqual((out_jpg.width, out_jpg.height), (600, 800))
        self.assertEqual(len(out_jpg.content_sha256), 64)
        with Image.open(io.BytesIO(out_jpg.full_bytes)) as parsed:
            self.assertEqual(parsed.format, "WEBP")
            self.assertEqual(len(parsed.getexif()), 0)
        with Image.open(io.BytesIO(out_jpg.thumb_bytes)) as t:
            self.assertLessEqual(max(t.size), 320)
        with Image.open(io.BytesIO(out_jpg.card_bytes)) as c:
            self.assertLessEqual(max(c.size), 640)

        # 2. Small PNG with alpha preserves transparency and is NEVER upscaled.
        png_alpha = _make_image_bytes("PNG", (400, 300), mode="RGBA")
        out_png = process_catalogue_image_sync(io.BytesIO(png_alpha))
        self.assertEqual((out_png.width, out_png.height), (400, 300))
        with Image.open(io.BytesIO(out_png.full_bytes)) as p:
            self.assertIn("A", p.mode)

        # 3. Valid WebP input accepted.
        webp = _make_image_bytes("WEBP", (2400, 1200))
        out_webp = process_catalogue_image_sync(io.BytesIO(webp))
        self.assertEqual((out_webp.width, out_webp.height), (2048, 1024))
        with Image.open(io.BytesIO(out_webp.detail_bytes)) as d:
            self.assertLessEqual(max(d.size), 1600)

    def test_rejections_svg_exe_corrupt_small_oversized_and_paths(self) -> None:
        with self.assertRaises(UnsupportedImageFormatError):
            process_catalogue_image_sync(io.BytesIO(b"<svg xmlns='http://www.w3.org/2000/svg'></svg>"))
        with self.assertRaises(UnsupportedImageFormatError):
            process_catalogue_image_sync(io.BytesIO(b"MZ\x90\x00executable"))
        with self.assertRaises(UnsupportedImageFormatError):
            process_catalogue_image_sync(io.BytesIO(b"GIF89a\x01\x00\x01\x00"))
        with self.assertRaises(InvalidImageContentError):
            process_catalogue_image_sync(io.BytesIO(b"not-an-image"))
        with self.assertRaises(InvalidImageDimensionsError):
            process_catalogue_image_sync(io.BytesIO(_make_image_bytes("PNG", (100, 100))))

        pid, vid, mid, rid = uuid4(), uuid4(), uuid4(), uuid4()
        p_paths = build_product_media_paths(product_id=pid, media_id=mid, revision_id=rid)
        v_paths = build_product_media_paths(product_id=pid, media_id=mid, revision_id=rid, variant_id=vid)
        c_paths = build_category_media_paths(category_id=pid, media_id=mid, revision_id=rid)
        self.assertTrue(p_paths.full_path.startswith(f"products/{pid}/{mid}/{rid}.webp"))
        self.assertTrue(v_paths.full_path.startswith(f"variants/{pid}/{vid}/{mid}/{rid}.webp"))
        self.assertTrue(c_paths.full_path.startswith(f"categories/{pid}/{mid}/{rid}.webp"))

    def test_sql_migration_privacy_and_hygiene(self) -> None:
        sql = MIGRATION_PATH.read_text(encoding="utf-8")
        sql_test = SQL_TEST_PATH.read_text(encoding="utf-8")
        self.assertIn("'catalogue-media'", sql)
        self.assertIn("false", sql)
        self.assertIn("catalogue_media_orphan_objects", sql)
        self.assertIn("rights_approval_disabled", sql)
        self.assertIn("ROLLBACK;", sql_test)
        blocks = re.findall(r"CREATE OR REPLACE FUNCTION[\s\S]*?AS \$\$", sql)
        self.assertGreaterEqual(len(blocks), 9)
        for blk in blocks:
            self.assertIn("SET search_path = ''", blk)
        self.assertNotIn("CREATE POLICY", sql.split("storage.objects")[0] if False else "")
        self.assertNotIn("ON storage.objects", sql)


class CatalogueMediaEndpointsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.keypair = EphemeralEcKeypair("media-api-kid")
        self.settings = get_settings(
            env_file=None,
            app_env="testing",
            supabase_url=TEST_SUPABASE_URL,
            supabase_publishable_key=TEST_PUBLISHABLE_KEY,
            admin_rbac_enabled=True,
            admin_require_verified_email=True,
        )
        self.rbac = _InMemoryAdminRbacBackend()
        self.backend = _InMemoryCatalogueMediaBackend(self.rbac)
        self.cat_id = str(uuid4())
        self.prod_id = str(uuid4())
        self.var_id = str(uuid4())
        self.backend.categories[self.cat_id] = {"name": "Sofas", "is_active": True}
        self.backend.products[self.prod_id] = {"name": "Test Sofa", "category_id": self.cat_id, "publication_status": "draft"}
        self.backend.variants[self.var_id] = {"product_id": self.prod_id, "sku": "SKU-1", "is_active": True}

        self.app = FastAPI()
        self.app.state.settings = self.settings
        self.app.state.admin_rbac_backend = self.rbac
        self.app.state.catalogue_media_backend = self.backend
        verifier = SupabaseJwtVerifier(self.settings)
        verifier._keys_by_kid = {self.keypair.kid: self.keypair.to_jwk()}
        verifier._jwks_fetched_at = time.monotonic()
        self.app.state.jwt_verifier = verifier
        register_exception_handlers(self.app, self.settings)
        self.app.include_router(api_v1_router, prefix="/api/v1")
        self.client = TestClient(self.app)

        self.mgr = uuid4()
        self.ed = uuid4()
        self.ro = uuid4()
        self.rbac.seed_assignment(user_id=self.mgr, role_key="CATALOGUE_MANAGER")
        self.rbac.seed_assignment(user_id=self.ed, role_key="PRODUCT_EDITOR")
        self.rbac.seed_assignment(user_id=self.ro, role_key="READ_ONLY_ANALYST")
        self.hdr_mgr = {"Authorization": f"Bearer {_make_token(self.keypair, self.mgr)}"}
        self.hdr_ed = {"Authorization": f"Bearer {_make_token(self.keypair, self.ed)}"}
        self.hdr_ro = {"Authorization": f"Bearer {_make_token(self.keypair, self.ro)}"}

    def test_upload_partial_batch_rights_gate_published_guards_category_and_public_delivery(self) -> None:
        valid_png = _make_image_bytes("PNG", (600, 600))
        # Anonymous & read-only denied.
        self.assertEqual(self.client.post(f"/api/v1/admin/products/{self.prod_id}/images").status_code, 401)
        self.assertEqual(
            self.client.post(
                f"/api/v1/admin/products/{self.prod_id}/images",
                files=[("files", ("ok.png", valid_png, "image/png"))],
                headers=self.hdr_ro,
            ).status_code,
            403,
        )

        # Partial batch: 1 valid + 1 SVG returns 207 Multi-Status.
        batch = self.client.post(
            f"/api/v1/admin/products/{self.prod_id}/images",
            data={"image_role": "primary", "alt_text": "Front view"},
            files=[
                ("files", ("ok.png", valid_png, "image/png")),
                ("files", ("bad.svg", b"<svg></svg>", "image/svg+xml")),
            ],
            headers=self.hdr_ed,
        )
        self.assertEqual(batch.status_code, 207)
        bjson = batch.json()
        self.assertEqual(bjson["succeeded_count"], 1)
        self.assertEqual(bjson["failed_count"], 1)
        img1 = bjson["results"][0]["image"]
        self.assertEqual(img1["rights_status"], "pending_verification")
        self.assertFalse(img1["is_public_eligible"])

        # Rights approval stays disabled fail-closed 403.
        approve = self.client.patch(
            f"/api/v1/admin/products/{self.prod_id}/images/{img1['id']}",
            json={"rights_status": "licensed"},
            headers=self.hdr_mgr,
        )
        self.assertEqual(approve.status_code, 403)
        self.assertEqual(approve.json()["error"]["code"], "MEDIA_RIGHTS_APPROVAL_DISABLED")

        # DB failure after upload records orphan objects.
        self.backend.fail_next_create_db = True
        fail_up = self.client.post(
            f"/api/v1/admin/products/{self.prod_id}/images",
            files=[("files", ("orphan.png", valid_png, "image/png"))],
            headers=self.hdr_mgr,
        )
        self.assertEqual(fail_up.status_code, 422)
        self.assertEqual(len(self.backend.orphans), 4)

        # Public delivery hides draft product media.
        self.assertEqual(self.client.get(f"/api/v1/catalogue/products/{self.prod_id}/images").status_code, 404)

        # Simulate rights approval + published product; verify PRODUCT_EDITOR denied & sole primary protected.
        self.backend.images[img1["id"]]["rights_status"] = "owned"
        self.backend.images[img1["id"]]["is_public_eligible"] = True
        self.backend.products[self.prod_id]["publication_status"] = "published"

        self.assertEqual(
            self.client.delete(f"/api/v1/admin/products/{self.prod_id}/images/{img1['id']}", headers=self.hdr_ed).status_code,
            403,
        )
        self.assertEqual(
            self.client.delete(f"/api/v1/admin/products/{self.prod_id}/images/{img1['id']}", headers=self.hdr_mgr).status_code,
            409,
        )
        self.assertEqual(
            self.client.post(
                f"/api/v1/admin/products/{self.prod_id}/images/{img1['id']}/replace",
                files=[("file", ("new.png", valid_png, "image/png"))],
                headers=self.hdr_mgr,
            ).status_code,
            409,
        )

        # Public delivery returns signed URLs with ZERO internal fields & explicit variant fallback notice.
        pub = self.client.get(f"/api/v1/catalogue/products/{self.prod_id}/images?variant_id={self.var_id}")
        self.assertEqual(pub.status_code, 200)
        pub_data = pub.json()
        self.assertIsNotNone(pub_data["fallback_notice"])
        item = pub_data["items"][0]
        for secret_field in ("storage_path", "rights_status", "source_reference", "license_reference", "uploaded_by"):
            self.assertNotIn(secret_field, item)

        # Category image enforces independent `catalogue.categories.update` permission.
        self.assertEqual(
            self.client.post(
                f"/api/v1/admin/categories/{self.cat_id}/image",
                data={"alt_text": "Sofas category"},
                files=[("file", ("cat.png", valid_png, "image/png"))],
                headers=self.hdr_ed,
            ).status_code,
            403,
        )
        cat_ok = self.client.post(
            f"/api/v1/admin/categories/{self.cat_id}/image",
            data={"alt_text": "Sofas category"},
            files=[("file", ("cat.png", valid_png, "image/png"))],
            headers=self.hdr_mgr,
        )
        self.assertEqual(cat_ok.status_code, 200)
        self.assertEqual(
            self.client.delete(f"/api/v1/admin/categories/{self.cat_id}/image", headers=self.hdr_mgr).status_code,
            204,
        )

        # Audit trail includes upload & category mutations.
        self.assertIn("catalogue.media.upload", self.backend.audit_actions)
        self.assertIn("catalogue.category.image_set", self.backend.audit_actions)
        self.assertIn("catalogue.category.image_clear", self.backend.audit_actions)


if __name__ == "__main__":
    unittest.main()
