"""Brand & Retailer directory services, logo processing & repository (PART 13.8)."""

from __future__ import annotations

import asyncio
import io
import math
import tempfile
from typing import Any, Protocol
from uuid import UUID, uuid4

from fastapi import status
from PIL import Image
from supabase import AsyncClient

from app.core.errors import AppError, ImageTooLargeError, InvalidImageContentError
from app.schemas.brands_retailers import (
    LOGO_MAX_BYTES,
    LOGO_MAX_DIMENSION,
    BrandCreateRequest,
    BrandListResponse,
    BrandResponse,
    BrandUpdateRequest,
    RetailerCreateRequest,
    RetailerDomainCreateRequest,
    RetailerDomainResponse,
    RetailerListResponse,
    RetailerResponse,
    RetailerUpdateRequest,
)
from app.schemas.media import CATALOGUE_MEDIA_BUCKET, CATALOGUE_SIGNED_URL_TTL_SECONDS
from app.services.catalogue_images import process_catalogue_image_sync

_LOGO_SEM = asyncio.Semaphore(4)


def _err(status_code: int, code: str, message: str) -> AppError:
    return AppError(
        status_code=status_code,
        code=code,
        message=message,
        headers={"Cache-Control": "private, no-store"},
    )


def _map_outcome(outcome: str, detail: str | None = None) -> None:
    if outcome == "forbidden":
        raise _err(status.HTTP_403_FORBIDDEN, "ADMIN_PERMISSION_DENIED", "You do not have permission for this brand/retailer action.")
    if outcome == "not_found":
        raise _err(status.HTTP_404_NOT_FOUND, "RESOURCE_NOT_FOUND", "Requested brand, retailer, or domain was not found.")
    if outcome == "duplicate_slug":
        raise _err(status.HTTP_409_CONFLICT, "SLUG_ALREADY_EXISTS", "A record with this slug already exists.")
    if outcome == "duplicate_domain":
        raise _err(status.HTTP_409_CONFLICT, "DOMAIN_ALREADY_EXISTS", "This hostname is already registered for the retailer.")
    if outcome == "published_integrity_violation":
        raise _err(status.HTTP_409_CONFLICT, "PUBLISHED_INTEGRITY_VIOLATION", "Cannot deactivate a brand referenced by published products.")
    if outcome == "conflict":
        raise _err(status.HTTP_409_CONFLICT, "CONFLICT", "Record was modified concurrently. Refresh and retry.")
    if outcome == "validation_failed":
        raise _err(status.HTTP_400_BAD_REQUEST, "VALIDATION_FAILED", detail or "Invalid brand/retailer data.")


async def process_logo_bytes(raw_bytes: bytes) -> tuple[bytes, int, int, str]:
    """Validates <= 5 MB JPEG/PNG/WebP logo, strips EXIF, preserves alpha, downscales <= 1024px."""
    if not raw_bytes:
        raise InvalidImageContentError(message="Uploaded logo file is empty.")
    if len(raw_bytes) > LOGO_MAX_BYTES:
        raise ImageTooLargeError(message=f"Logo exceeds maximum allowed size of {LOGO_MAX_BYTES} bytes.")

    async with _LOGO_SEM:
        def _sync() -> tuple[bytes, int, int, str]:
            with tempfile.SpooledTemporaryFile(max_size=2 * 1024 * 1024, mode="w+b") as spool:
                spool.write(raw_bytes)
                spool.seek(0)
                processed = process_catalogue_image_sync(spool, min_dimension=32)
                # Downscale logos strictly to <= 1024px without upscaling.
                with Image.open(io.BytesIO(processed.full_bytes)) as img:
                    if max(img.size) > LOGO_MAX_DIMENSION:
                        img.thumbnail((LOGO_MAX_DIMENSION, LOGO_MAX_DIMENSION), Image.Resampling.LANCZOS)
                        buf = io.BytesIO()
                        img.save(buf, format="WEBP", quality=85, method=4)
                        data = buf.getvalue()
                        w, h = img.size
                    else:
                        data = processed.full_bytes
                        w, h = processed.width, processed.height
                return data, w, h, processed.content_sha256

        return await asyncio.to_thread(_sync)


class BrandRetailerBackend(Protocol):
    async def list_brands(self, *, page: int, limit: int, search: str | None, is_active: bool | None) -> BrandListResponse: ...
    async def get_brand(self, brand_id: UUID) -> BrandResponse: ...
    async def create_brand(self, *, actor_user_id: UUID, payload: BrandCreateRequest, request_id: str | None) -> BrandResponse: ...
    async def update_brand(self, *, actor_user_id: UUID, brand_id: UUID, payload: BrandUpdateRequest, request_id: str | None) -> BrandResponse: ...
    async def set_brand_active(self, *, actor_user_id: UUID, brand_id: UUID, is_active: bool, expected_updated_at: str | None, request_id: str | None) -> BrandResponse: ...
    async def list_brand_products(self, brand_id: UUID) -> list[dict[str, Any]]: ...
    async def list_retailers(self, *, page: int, limit: int, search: str | None, is_active: bool | None) -> RetailerListResponse: ...
    async def get_retailer(self, retailer_id: UUID) -> RetailerResponse: ...
    async def create_retailer(self, *, actor_user_id: UUID, payload: RetailerCreateRequest, request_id: str | None) -> RetailerResponse: ...
    async def update_retailer(self, *, actor_user_id: UUID, retailer_id: UUID, payload: RetailerUpdateRequest, request_id: str | None) -> RetailerResponse: ...
    async def set_retailer_active(self, *, actor_user_id: UUID, retailer_id: UUID, is_active: bool, expected_updated_at: str | None, request_id: str | None) -> RetailerResponse: ...
    async def list_retailer_offers(self, retailer_id: UUID) -> list[dict[str, Any]]: ...
    async def list_retailer_domains(self, retailer_id: UUID) -> list[RetailerDomainResponse]: ...
    async def add_retailer_domain(self, *, actor_user_id: UUID, retailer_id: UUID, payload: RetailerDomainCreateRequest, request_id: str | None) -> RetailerDomainResponse: ...
    async def revoke_retailer_domain(self, *, actor_user_id: UUID, retailer_id: UUID, domain_id: UUID, request_id: str | None) -> RetailerDomainResponse: ...
    async def upload_logo(self, *, entity_type: str, entity_id: UUID, actor_user_id: UUID, raw_bytes: bytes, alt_text: str, request_id: str | None) -> dict[str, Any]: ...
    async def clear_logo(self, *, entity_type: str, entity_id: UUID, actor_user_id: UUID, request_id: str | None) -> None: ...


class SupabaseBrandRetailerRepository:
    def __init__(self, admin_client: AsyncClient) -> None:
        self._client = admin_client

    async def _sign(self, path: str | None) -> str | None:
        if not path:
            return None
        try:
            r = await self._client.storage.from_(CATALOGUE_MEDIA_BUCKET).create_signed_url(path, CATALOGUE_SIGNED_URL_TTL_SECONDS)
            return str(r.get("signedURL") or r.get("signedUrl") or "") or None if isinstance(r, dict) else None
        except Exception:
            return None

    async def list_brands(self, *, page: int, limit: int, search: str | None, is_active: bool | None) -> BrandListResponse:
        b_res = await self._client.table("furniture_brands").select("*").order("name").execute()
        p_res = await self._client.table("furniture_products").select("brand_id").execute()
        counts: dict[str, int] = {}
        for p in (p_res.data or []):
            if isinstance(p, dict) and p.get("brand_id"):
                bid = str(p["brand_id"])
                counts[bid] = counts.get(bid, 0) + 1
        q = search.strip().lower() if search and search.strip() else None
        filtered = [
            b for b in (b_res.data or [])
            if isinstance(b, dict)
            and (is_active is None or bool(b.get("is_active", False)) == is_active)
            and (not q or q in str(b.get("name") or "").lower() or q in str(b.get("slug") or "").lower())
        ]
        total = len(filtered)
        offset = (page - 1) * limit
        items = [
            BrandResponse(
                id=UUID(str(b["id"])), name=b["name"], slug=b["slug"], description=b.get("description"),
                logo_path=b.get("logo_path"), logo_url=await self._sign(b.get("logo_path")),
                website_url=b.get("website_url"), country_code=b.get("country_code"),
                verification_status=b.get("verification_status") or "unverified",
                source_reference=b.get("source_reference"), is_active=bool(b.get("is_active", False)),
                product_count=counts.get(str(b["id"]), 0),
                created_at=b["created_at"], updated_at=b["updated_at"],
            )
            for b in filtered[offset : offset + limit]
        ]
        return BrandListResponse(items=items, total=total, page=page, limit=limit, total_pages=math.ceil(total / limit) if total else 0)

    async def get_brand(self, brand_id: UUID) -> BrandResponse:
        res = await self._client.table("furniture_brands").select("*").eq("id", str(brand_id)).execute()
        if not res.data:
            _map_outcome("not_found")
        b = res.data[0]
        p_res = await self._client.table("furniture_products").select("id").eq("brand_id", str(brand_id)).execute()
        return BrandResponse(
            id=UUID(str(b["id"])), name=b["name"], slug=b["slug"], description=b.get("description"),
            logo_path=b.get("logo_path"), logo_url=await self._sign(b.get("logo_path")),
            website_url=b.get("website_url"), country_code=b.get("country_code"),
            verification_status=b.get("verification_status") or "unverified",
            source_reference=b.get("source_reference"), is_active=bool(b.get("is_active", False)),
            product_count=len(p_res.data or []),
            created_at=b["created_at"], updated_at=b["updated_at"],
        )

    async def create_brand(self, *, actor_user_id: UUID, payload: BrandCreateRequest, request_id: str | None) -> BrandResponse:
        rpc = await self._client.rpc("admin_create_furniture_brand", {
            "p_actor_user_id": str(actor_user_id), "p_name": payload.name, "p_slug": payload.slug,
            "p_description": payload.description, "p_website_url": payload.website_url,
            "p_country_code": payload.country_code, "p_source_reference": payload.source_reference,
            "p_request_id": request_id,
        }).execute()
        d = rpc.data if isinstance(rpc.data, dict) else {}
        if d.get("outcome") != "created":
            _map_outcome(str(d.get("outcome") or "error"), d.get("detail"))
        return await self.get_brand(UUID(str(d["brand"]["id"])))

    async def update_brand(self, *, actor_user_id: UUID, brand_id: UUID, payload: BrandUpdateRequest, request_id: str | None) -> BrandResponse:
        fs = payload.model_fields_set
        rpc = await self._client.rpc("admin_update_furniture_brand", {
            "p_actor_user_id": str(actor_user_id), "p_brand_id": str(brand_id),
            "p_expected_updated_at": payload.expected_updated_at.isoformat() if payload.expected_updated_at else None,
            "p_patch_name": "name" in fs, "p_name": payload.name,
            "p_patch_slug": "slug" in fs, "p_slug": payload.slug,
            "p_patch_description": "description" in fs, "p_description": payload.description,
            "p_patch_website_url": "website_url" in fs, "p_website_url": payload.website_url,
            "p_patch_country_code": "country_code" in fs, "p_country_code": payload.country_code,
            "p_patch_source_reference": "source_reference" in fs, "p_source_reference": payload.source_reference,
            "p_request_id": request_id,
        }).execute()
        d = rpc.data if isinstance(rpc.data, dict) else {}
        if d.get("outcome") != "updated":
            _map_outcome(str(d.get("outcome") or "error"), d.get("detail"))
        return await self.get_brand(brand_id)

    async def set_brand_active(self, *, actor_user_id: UUID, brand_id: UUID, is_active: bool, expected_updated_at: str | None, request_id: str | None) -> BrandResponse:
        rpc = await self._client.rpc("admin_set_brand_active", {
            "p_actor_user_id": str(actor_user_id), "p_brand_id": str(brand_id),
            "p_is_active": is_active, "p_expected_updated_at": expected_updated_at, "p_request_id": request_id,
        }).execute()
        d = rpc.data if isinstance(rpc.data, dict) else {}
        if d.get("outcome") != "updated":
            _map_outcome(str(d.get("outcome") or "error"), d.get("detail"))
        return await self.get_brand(brand_id)

    async def list_brand_products(self, brand_id: UUID) -> list[dict[str, Any]]:
        res = await self._client.table("furniture_products").select("id, name, slug, publication_status").eq("brand_id", str(brand_id)).order("name").execute()
        return [r for r in (res.data or []) if isinstance(r, dict)]

    async def list_retailers(self, *, page: int, limit: int, search: str | None, is_active: bool | None) -> RetailerListResponse:
        r_res = await self._client.table("furniture_retailers").select("*").order("name").execute()
        d_res = await self._client.table("furniture_retailer_domains").select("retailer_id, is_active, verification_status").execute()
        o_res = await self._client.table("furniture_retailer_offers").select("retailer_id, offer_status").execute()
        dom_counts: dict[str, int] = {}
        for d in (d_res.data or []):
            if isinstance(d, dict) and d.get("is_active") and d.get("verification_status") == "verified":
                rid = str(d["retailer_id"])
                dom_counts[rid] = dom_counts.get(rid, 0) + 1
        off_total: dict[str, int] = {}
        off_active: dict[str, int] = {}
        for o in (o_res.data or []):
            if isinstance(o, dict) and o.get("retailer_id"):
                rid = str(o["retailer_id"])
                off_total[rid] = off_total.get(rid, 0) + 1
                if o.get("offer_status") == "active":
                    off_active[rid] = off_active.get(rid, 0) + 1
        q = search.strip().lower() if search and search.strip() else None
        filtered = [
            r for r in (r_res.data or [])
            if isinstance(r, dict)
            and (is_active is None or bool(r.get("is_active", False)) == is_active)
            and (not q or q in str(r.get("name") or "").lower() or q in str(r.get("slug") or "").lower())
        ]
        total = len(filtered)
        offset = (page - 1) * limit
        items = [
            RetailerResponse(
                id=UUID(str(r["id"])), name=r["name"], slug=r["slug"], description=r.get("description"),
                logo_path=r.get("logo_path"), logo_url=await self._sign(r.get("logo_path")),
                website_url=r.get("website_url"), country_code=r.get("country_code"),
                verification_status=r.get("verification_status") or "unverified",
                source_reference=r.get("source_reference"), is_active=bool(r.get("is_active", False)),
                approved_domain_count=dom_counts.get(str(r["id"]), 0),
                offer_count=off_total.get(str(r["id"]), 0),
                eligible_offer_count=off_active.get(str(r["id"]), 0) if r.get("is_active") else 0,
                created_at=r["created_at"], updated_at=r["updated_at"],
            )
            for r in filtered[offset : offset + limit]
        ]
        return RetailerListResponse(items=items, total=total, page=page, limit=limit, total_pages=math.ceil(total / limit) if total else 0)

    async def get_retailer(self, retailer_id: UUID) -> RetailerResponse:
        r_res = await self._client.table("furniture_retailers").select("*").eq("id", str(retailer_id)).execute()
        if not r_res.data:
            _map_outcome("not_found")
        r = r_res.data[0]
        d_res = await self._client.table("furniture_retailer_domains").select("id").eq("retailer_id", str(retailer_id)).eq("is_active", True).eq("verification_status", "verified").execute()
        o_res = await self._client.table("furniture_retailer_offers").select("offer_status").eq("retailer_id", str(retailer_id)).execute()
        offers = [o for o in (o_res.data or []) if isinstance(o, dict)]
        return RetailerResponse(
            id=UUID(str(r["id"])), name=r["name"], slug=r["slug"], description=r.get("description"),
            logo_path=r.get("logo_path"), logo_url=await self._sign(r.get("logo_path")),
            website_url=r.get("website_url"), country_code=r.get("country_code"),
            verification_status=r.get("verification_status") or "unverified",
            source_reference=r.get("source_reference"), is_active=bool(r.get("is_active", False)),
            approved_domain_count=len(d_res.data or []),
            offer_count=len(offers),
            eligible_offer_count=sum(1 for o in offers if o.get("offer_status") == "active") if r.get("is_active") else 0,
            created_at=r["created_at"], updated_at=r["updated_at"],
        )

    async def create_retailer(self, *, actor_user_id: UUID, payload: RetailerCreateRequest, request_id: str | None) -> RetailerResponse:
        rpc = await self._client.rpc("admin_create_furniture_retailer", {
            "p_actor_user_id": str(actor_user_id), "p_name": payload.name, "p_slug": payload.slug,
            "p_description": payload.description, "p_website_url": payload.website_url,
            "p_country_code": payload.country_code, "p_source_reference": payload.source_reference,
            "p_request_id": request_id,
        }).execute()
        d = rpc.data if isinstance(rpc.data, dict) else {}
        if d.get("outcome") != "created":
            _map_outcome(str(d.get("outcome") or "error"), d.get("detail"))
        return await self.get_retailer(UUID(str(d["retailer"]["id"])))

    async def update_retailer(self, *, actor_user_id: UUID, retailer_id: UUID, payload: RetailerUpdateRequest, request_id: str | None) -> RetailerResponse:
        fs = payload.model_fields_set
        rpc = await self._client.rpc("admin_update_furniture_retailer", {
            "p_actor_user_id": str(actor_user_id), "p_retailer_id": str(retailer_id),
            "p_expected_updated_at": payload.expected_updated_at.isoformat() if payload.expected_updated_at else None,
            "p_patch_name": "name" in fs, "p_name": payload.name,
            "p_patch_slug": "slug" in fs, "p_slug": payload.slug,
            "p_patch_description": "description" in fs, "p_description": payload.description,
            "p_patch_website_url": "website_url" in fs, "p_website_url": payload.website_url,
            "p_patch_country_code": "country_code" in fs, "p_country_code": payload.country_code,
            "p_patch_source_reference": "source_reference" in fs, "p_source_reference": payload.source_reference,
            "p_request_id": request_id,
        }).execute()
        d = rpc.data if isinstance(rpc.data, dict) else {}
        if d.get("outcome") != "updated":
            _map_outcome(str(d.get("outcome") or "error"), d.get("detail"))
        return await self.get_retailer(retailer_id)

    async def set_retailer_active(self, *, actor_user_id: UUID, retailer_id: UUID, is_active: bool, expected_updated_at: str | None, request_id: str | None) -> RetailerResponse:
        rpc = await self._client.rpc("admin_set_retailer_active", {
            "p_actor_user_id": str(actor_user_id), "p_retailer_id": str(retailer_id),
            "p_is_active": is_active, "p_expected_updated_at": expected_updated_at, "p_request_id": request_id,
        }).execute()
        d = rpc.data if isinstance(rpc.data, dict) else {}
        if d.get("outcome") != "updated":
            _map_outcome(str(d.get("outcome") or "error"), d.get("detail"))
        return await self.get_retailer(retailer_id)

    async def list_retailer_offers(self, retailer_id: UUID) -> list[dict[str, Any]]:
        res = await self._client.table("furniture_retailer_offers").select("*").eq("retailer_id", str(retailer_id)).order("updated_at", desc=True).execute()
        return [r for r in (res.data or []) if isinstance(r, dict)]

    async def list_retailer_domains(self, retailer_id: UUID) -> list[RetailerDomainResponse]:
        res = await self._client.table("furniture_retailer_domains").select("*").eq("retailer_id", str(retailer_id)).order("hostname").execute()
        return [RetailerDomainResponse(**r) for r in (res.data or []) if isinstance(r, dict)]

    async def add_retailer_domain(self, *, actor_user_id: UUID, retailer_id: UUID, payload: RetailerDomainCreateRequest, request_id: str | None) -> RetailerDomainResponse:
        rpc = await self._client.rpc("admin_add_retailer_domain", {
            "p_actor_user_id": str(actor_user_id), "p_retailer_id": str(retailer_id),
            "p_hostname": payload.hostname, "p_allow_subdomains": payload.allow_subdomains,
            "p_verification_reference": payload.verification_reference, "p_request_id": request_id,
        }).execute()
        d = rpc.data if isinstance(rpc.data, dict) else {}
        if d.get("outcome") != "created":
            _map_outcome(str(d.get("outcome") or "error"), d.get("detail"))
        return RetailerDomainResponse(**d["domain"])

    async def revoke_retailer_domain(self, *, actor_user_id: UUID, retailer_id: UUID, domain_id: UUID, request_id: str | None) -> RetailerDomainResponse:
        rpc = await self._client.rpc("admin_revoke_retailer_domain", {
            "p_actor_user_id": str(actor_user_id), "p_retailer_id": str(retailer_id),
            "p_domain_id": str(domain_id), "p_request_id": request_id,
        }).execute()
        d = rpc.data if isinstance(rpc.data, dict) else {}
        if d.get("outcome") != "revoked":
            _map_outcome(str(d.get("outcome") or "error"))
        return RetailerDomainResponse(**d["domain"])

    async def upload_logo(self, *, entity_type: str, entity_id: UUID, actor_user_id: UUID, raw_bytes: bytes, alt_text: str, request_id: str | None) -> dict[str, Any]:
        _ = request_id
        data, w, h, sha = await process_logo_bytes(raw_bytes)
        mid = uuid4()
        rev = uuid4()
        prefix = "brands" if entity_type == "brand" else "retailers"
        table = "furniture_brands" if entity_type == "brand" else "furniture_retailers"
        obj_path = f"{prefix}/{entity_id}/{mid}/{rev}.webp"
        bucket = self._client.storage.from_(CATALOGUE_MEDIA_BUCKET)
        await bucket.upload(path=obj_path, file=data, file_options={"content-type": "image/webp", "upsert": "false"})
        try:
            old_res = await self._client.table(table).select("logo_path").eq("id", str(entity_id)).execute()
            if not old_res.data:
                await bucket.remove([obj_path])
                _map_outcome("not_found")
            old_path = old_res.data[0].get("logo_path")
            await self._client.table(table).update({
                "logo_path": obj_path, "logo_media_id": str(mid), "logo_revision_id": str(rev),
                "logo_alt_text": alt_text[:280], "logo_width": w, "logo_height": h,
                "logo_size_bytes": len(data), "logo_content_type": "image/webp",
                "logo_sha256": sha, "logo_rights_status": "pending_verification",
                "logo_uploaded_by": str(actor_user_id),
            }).eq("id", str(entity_id)).execute()
            await self._client.rpc("record_admin_audit_log", {
                "p_actor_user_id": str(actor_user_id),
                "p_action": f"catalogue.{entity_type}.logo_update",
                "p_resource_type": table, "p_resource_id": str(entity_id),
                "p_request_id": request_id, "p_outcome": "succeeded",
                "p_change_summary": {"width": w, "height": h, "size_bytes": len(data)},
                "p_reason": f"Updated {entity_type} logo (rights pending verification).",
            }).execute()
            if old_path:
                try:
                    await bucket.remove([str(old_path)])
                except Exception:
                    await self._client.table("catalogue_media_orphan_objects").insert({
                        "bucket_name": CATALOGUE_MEDIA_BUCKET, "object_path": str(old_path), "reason": "logo_superseded", "status": "pending",
                    }).execute()
            return {"logo_path": obj_path, "logo_url": await self._sign(obj_path), "width": w, "height": h, "size_bytes": len(data)}
        except AppError:
            raise
        except Exception as exc:
            try:
                await bucket.remove([obj_path])
            except Exception:
                pass
            raise _err(status.HTTP_503_SERVICE_UNAVAILABLE, "LOGO_UPLOAD_FAILED", "Unable to persist logo metadata.") from exc

    async def clear_logo(self, *, entity_type: str, entity_id: UUID, actor_user_id: UUID, request_id: str | None) -> None:
        _ = actor_user_id, request_id
        table = "furniture_brands" if entity_type == "brand" else "furniture_retailers"
        old_res = await self._client.table(table).select("logo_path").eq("id", str(entity_id)).execute()
        if not old_res.data:
            _map_outcome("not_found")
        old_path = old_res.data[0].get("logo_path")
        await self._client.table(table).update({
            "logo_path": None, "logo_media_id": None, "logo_revision_id": None,
            "logo_alt_text": None, "logo_width": None, "logo_height": None,
            "logo_size_bytes": None, "logo_content_type": None, "logo_sha256": None,
            "logo_rights_status": "pending_verification", "logo_uploaded_by": None,
        }).eq("id", str(entity_id)).execute()
        if old_path:
            try:
                await self._client.storage.from_(CATALOGUE_MEDIA_BUCKET).remove([str(old_path)])
            except Exception:
                await self._client.table("catalogue_media_orphan_objects").insert({
                    "bucket_name": CATALOGUE_MEDIA_BUCKET, "object_path": str(old_path), "reason": "logo_cleared", "status": "pending",
                }).execute()
