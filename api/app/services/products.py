"""Product CRUD, Variant Management, and Publication Readiness Validator (PART 13.5)."""

from __future__ import annotations

import math
from typing import Any, Protocol
from uuid import UUID

from fastapi import status
from supabase import AsyncClient

from app.core.errors import AppError
from app.core.logging import get_logger
from app.schemas.products import (
    PUBLICATION_POLICY_VERSION,
    BrandOption,
    CategoryOption,
    ProductClassificationsRequest,
    ProductCreateRequest,
    ProductDetailResponse,
    ProductLifecycleRequest,
    ProductListResponse,
    ProductLookupOptionsResponse,
    ProductSortField,
    ProductStatsResponse,
    ProductSummaryResponse,
    ProductUpdateRequest,
    PublicationReadinessResponse,
    ReadinessIssue,
    SortOrder,
    StyleOption,
    VariantCreateRequest,
    VariantResponse,
    VariantUpdateRequest,
)
from app.schemas.rooms import ROOM_TYPES

_logger = get_logger("ruumivo.api.products")
_VERIFIED_RIGHTS = frozenset({"licensed", "manufacturer_authorized", "owned"})


def _err(status_code: int, code: str, message: str) -> AppError:
    return AppError(
        status_code=status_code,
        code=code,
        message=message,
        headers={"Cache-Control": "private, no-store"},
    )


class ProductPublicationValidator:
    """Centralized deterministic publication-readiness policy (`pub-policy-v1.0.0`)."""

    @staticmethod
    def evaluate(
        *,
        name: str,
        slug: str,
        category_effectively_active: bool,
        brand_id: str | None,
        brand_is_active: bool | None,
        short_description: str | None,
        description: str | None,
        active_variant_count: int,
        missing_required_attribute_count: int,
        has_primary_verified_image: bool,
        active_offer_count: int,
    ) -> PublicationReadinessResponse:
        issues: list[ReadinessIssue] = []
        warnings: list[ReadinessIssue] = []

        if len(name.strip()) < 2 or len(slug.strip()) < 2:
            issues.append(ReadinessIssue(code="invalid_identity", message="Valid product name and slug are required."))
        if not category_effectively_active:
            issues.append(
                ReadinessIssue(code="category_inactive", message="Assigned category (or an ancestor) is inactive.")
            )
        if brand_id is not None and not bool(brand_is_active):
            issues.append(ReadinessIssue(code="brand_inactive", message="Assigned brand is inactive or missing."))
        if not (short_description and short_description.strip()):
            issues.append(
                ReadinessIssue(
                    code="missing_short_description",
                    message="Short description is required before publishing.",
                )
            )
        if not (description and description.strip()):
            issues.append(
                ReadinessIssue(
                    code="missing_description",
                    message="Detailed description is required before publishing.",
                )
            )
        if active_variant_count < 1:
            issues.append(
                ReadinessIssue(
                    code="missing_active_variant",
                    message="At least one active variant is required before publishing.",
                )
            )
        if missing_required_attribute_count > 0:
            issues.append(
                ReadinessIssue(
                    code="missing_required_attributes",
                    message=f"{missing_required_attribute_count} required category attribute(s) missing.",
                )
            )
        if not has_primary_verified_image:
            issues.append(
                ReadinessIssue(
                    code="missing_primary_verified_image",
                    message="A rights-verified primary image (PART 13.6) is required before publishing.",
                )
            )
        if active_offer_count == 0:
            warnings.append(
                ReadinessIssue(
                    code="no_active_offers",
                    message="No active retailer offers exist; product must not be presented as purchasable.",
                )
            )

        return PublicationReadinessResponse(
            is_ready=len(issues) == 0,
            blocking_issues=issues,
            warnings=warnings,
            validation_policy_version=PUBLICATION_POLICY_VERSION,
        )


def _map_outcome(outcome: str, detail: str | None = None) -> None:
    if outcome == "forbidden":
        raise _err(status.HTTP_403_FORBIDDEN, "ADMIN_PERMISSION_DENIED", "You do not have permission for this product action.")
    if outcome == "not_found":
        raise _err(status.HTTP_404_NOT_FOUND, "PRODUCT_OR_VARIANT_NOT_FOUND", "Requested product or variant was not found.")
    if outcome == "duplicate_slug":
        raise _err(status.HTTP_409_CONFLICT, "PRODUCT_SLUG_EXISTS", "A product with this URL slug already exists.")
    if outcome == "duplicate_sku":
        raise _err(status.HTTP_409_CONFLICT, "VARIANT_SKU_EXISTS", "A variant with this SKU already exists.")
    if outcome == "conflict":
        raise _err(status.HTTP_409_CONFLICT, "PRODUCT_CONFLICT", "This record was modified by another administrator. Refresh and retry.")
    if outcome == "published_slug_locked":
        raise _err(status.HTTP_409_CONFLICT, "PUBLISHED_SLUG_LOCKED", "Unpublish the product before changing its slug.")
    if outcome == "published_integrity_violation":
        raise _err(status.HTTP_409_CONFLICT, "PUBLISHED_INTEGRITY_VIOLATION", "This change would invalidate a published product.")
    if outcome == "has_dependencies":
        raise _err(status.HTTP_409_CONFLICT, "VARIANT_HAS_DEPENDENCIES", "Variant cannot be deleted while images or retailer offers reference it.")
    if outcome == "invalid_transition":
        raise _err(status.HTTP_409_CONFLICT, "INVALID_LIFECYCLE_TRANSITION", "Requested publication state transition is not permitted.")
    if outcome == "not_ready":
        raise _err(status.HTTP_409_CONFLICT, "PRODUCT_NOT_READY_FOR_PUBLICATION", "Product failed publication readiness checks.")
    if outcome in {"invalid_reference", "validation_failed"}:
        raise _err(status.HTTP_400_BAD_REQUEST, "PRODUCT_VALIDATION_FAILED", detail or "Invalid product reference or field value.")


def filter_and_paginate_products(
    summaries: list[ProductSummaryResponse],
    sku_index_by_product: dict[str, set[str]],
    stats: ProductStatsResponse,
    *,
    page: int,
    limit: int,
    search: str | None,
    publication_status: str | None,
    category_id: UUID | None,
    brand_id: UUID | None,
    style_id: UUID | None,
    room_type: str | None,
    has_active_variant: bool | None,
    sort_by: ProductSortField,
    sort_order: SortOrder,
) -> ProductListResponse:
    q = search.strip().lower() if search and search.strip() else None
    filtered: list[ProductSummaryResponse] = []
    for p in summaries:
        if publication_status and p.publication_status != publication_status:
            continue
        if category_id and p.category_id != category_id:
            continue
        if brand_id and p.brand_id != brand_id:
            continue
        if style_id and style_id not in p.style_ids:
            continue
        if room_type and room_type not in p.room_types:
            continue
        if has_active_variant is not None and (p.active_variant_count > 0) != has_active_variant:
            continue
        if q:
            skus = sku_index_by_product.get(str(p.id), set())
            model = (p.manufacturer_model_number or "").lower()
            if (
                q not in p.name.lower()
                and q not in p.slug.lower()
                and q not in model
                and not any(q in sku for sku in skus)
            ):
                continue
        filtered.append(p)

    reverse = sort_order == "desc"
    if sort_by == "name":
        filtered.sort(key=lambda x: (x.name.lower(), str(x.id)), reverse=reverse)
    elif sort_by == "created_at":
        filtered.sort(key=lambda x: (x.created_at, str(x.id)), reverse=reverse)
    elif sort_by == "published_at":
        filtered.sort(key=lambda x: (x.published_at is not None, x.published_at or x.created_at, str(x.id)), reverse=reverse)
    else:
        filtered.sort(key=lambda x: (x.updated_at, str(x.id)), reverse=reverse)

    total = len(filtered)
    total_pages = math.ceil(total / limit) if total > 0 else 0
    offset = (page - 1) * limit
    return ProductListResponse(
        items=filtered[offset : offset + limit],
        total=total,
        page=page,
        limit=limit,
        total_pages=total_pages,
        stats=stats,
    )


class ProductBackend(Protocol):
    async def get_lookup_options(self) -> ProductLookupOptionsResponse: ...
    async def list_products(
        self,
        *,
        page: int,
        limit: int,
        search: str | None,
        publication_status: str | None,
        category_id: UUID | None,
        brand_id: UUID | None,
        style_id: UUID | None,
        room_type: str | None,
        has_active_variant: bool | None,
        sort_by: ProductSortField,
        sort_order: SortOrder,
    ) -> ProductListResponse: ...
    async def get_product(self, product_id: UUID) -> ProductDetailResponse: ...
    async def create_product(self, *, actor_user_id: UUID, payload: ProductCreateRequest, request_id: str | None) -> ProductDetailResponse: ...
    async def update_product(self, *, actor_user_id: UUID, product_id: UUID, payload: ProductUpdateRequest, request_id: str | None) -> ProductDetailResponse: ...
    async def replace_classifications(self, *, actor_user_id: UUID, product_id: UUID, payload: ProductClassificationsRequest, request_id: str | None) -> ProductDetailResponse: ...
    async def get_readiness(self, product_id: UUID) -> PublicationReadinessResponse: ...
    async def transition_status(self, *, actor_user_id: UUID, product_id: UUID, target_status: str, payload: ProductLifecycleRequest, request_id: str | None) -> ProductDetailResponse: ...
    async def list_variants(self, product_id: UUID) -> list[VariantResponse]: ...
    async def get_variant(self, product_id: UUID, variant_id: UUID) -> VariantResponse: ...
    async def create_variant(self, *, actor_user_id: UUID, product_id: UUID, payload: VariantCreateRequest, request_id: str | None) -> VariantResponse: ...
    async def update_variant(self, *, actor_user_id: UUID, product_id: UUID, variant_id: UUID, payload: VariantUpdateRequest, request_id: str | None) -> VariantResponse: ...
    async def delete_variant(self, *, actor_user_id: UUID, product_id: UUID, variant_id: UUID, request_id: str | None) -> None: ...


class SupabaseProductRepository:
    """Authoritative PostgreSQL repository using batched reads (no N+1) and audited RPCs."""

    def __init__(self, admin_client: AsyncClient) -> None:
        self._client = admin_client

    async def get_lookup_options(self) -> ProductLookupOptionsResponse:
        try:
            cats = await self._client.table("furniture_categories").select("id, slug, name, parent_id, is_active").order("sort_order").order("name").execute()
            brands = await self._client.table("furniture_brands").select("id, slug, name").eq("is_active", True).order("name").execute()
            styles = await self._client.table("interior_styles").select("id, slug, name, category").eq("is_active", True).order("sort_order").order("name").execute()
        except Exception as exc:
            _logger.error("Failed loading catalogue lookup options (%s)", type(exc).__name__)
            raise _err(status.HTTP_503_SERVICE_UNAVAILABLE, "CATALOGUE_SERVICE_UNAVAILABLE", "Unable to load catalogue options.") from exc

        return ProductLookupOptionsResponse(
            categories=[CategoryOption(**r) for r in (cats.data or []) if isinstance(r, dict)],
            brands=[BrandOption(**r) for r in (brands.data or []) if isinstance(r, dict)],
            styles=[StyleOption(**r) for r in (styles.data or []) if isinstance(r, dict)],
            room_types=list(ROOM_TYPES),
        )

    async def _load_snapshot(self) -> tuple[
        list[dict[str, Any]],
        dict[str, dict[str, Any]],
        dict[str, dict[str, Any]],
        dict[str, list[dict[str, Any]]],
        dict[str, list[dict[str, Any]]],
        dict[str, list[UUID]],
        dict[str, list[str]],
        dict[str, int],
        dict[str, int],
    ]:
        try:
            prods = await self._client.table("furniture_products").select("id, category_id, brand_id, name, slug, short_description, description, manufacturer_model_number, publication_status, created_at, updated_at, published_at, archived_at").execute()
            cats = await self._client.table("furniture_categories").select("id, name, parent_id, is_active").execute()
            brands = await self._client.table("furniture_brands").select("id, name, is_active").execute()
            vars_r = await self._client.table("furniture_product_variants").select("id, product_id, sku, variant_name, is_default, manufacturer_variant_identifier, color_name, color_hex, width_mm, depth_mm, height_mm, weight_grams, is_active, created_at, updated_at").execute()
            imgs = await self._client.table("furniture_product_images").select("product_id, storage_path, alt_text, image_role, rights_status, is_public_eligible, media_status, sort_order").execute()
            stys = await self._client.table("furniture_product_styles").select("product_id, style_id").execute()
            rms = await self._client.table("furniture_product_room_types").select("product_id, room_type").execute()
            offers = await self._client.table("furniture_retailer_offers").select("variant_id, offer_status").execute()
            attrs = await self._client.table("furniture_product_attribute_values").select("product_id").execute()
        except Exception as exc:
            _logger.error("Failed loading furniture products snapshot (%s)", type(exc).__name__)
            raise _err(status.HTTP_503_SERVICE_UNAVAILABLE, "CATALOGUE_SERVICE_UNAVAILABLE", "Product database is temporarily unavailable.") from exc

        cat_map = {str(r["id"]): r for r in (cats.data or []) if isinstance(r, dict) and r.get("id")}
        brand_map = {str(r["id"]): r for r in (brands.data or []) if isinstance(r, dict) and r.get("id")}
        var_map: dict[str, list[dict[str, Any]]] = {}
        var_to_prod: dict[str, str] = {}
        for v in (vars_r.data or []):
            if isinstance(v, dict) and v.get("product_id"):
                pid = str(v["product_id"])
                var_map.setdefault(pid, []).append(v)
                if v.get("id"):
                    var_to_prod[str(v["id"])] = pid

        img_map: dict[str, list[dict[str, Any]]] = {}
        for im in (imgs.data or []):
            if isinstance(im, dict) and im.get("product_id") and im.get("media_status", "ready") == "ready":
                img_map.setdefault(str(im["product_id"]), []).append(im)

        sty_map: dict[str, list[UUID]] = {}
        for s in (stys.data or []):
            if isinstance(s, dict) and s.get("product_id") and s.get("style_id"):
                sty_map.setdefault(str(s["product_id"]), []).append(UUID(str(s["style_id"])))

        rm_map: dict[str, list[str]] = {}
        for r in (rms.data or []):
            if isinstance(r, dict) and r.get("product_id") and r.get("room_type"):
                rm_map.setdefault(str(r["product_id"]), []).append(str(r["room_type"]))

        active_offers: dict[str, int] = {}
        for o in (offers.data or []):
            if isinstance(o, dict) and o.get("offer_status") == "active":
                pid = var_to_prod.get(str(o.get("variant_id") or ""))
                if pid:
                    active_offers[pid] = active_offers.get(pid, 0) + 1

        attr_counts: dict[str, int] = {}
        for a in (attrs.data or []):
            if isinstance(a, dict) and a.get("product_id"):
                pid = str(a["product_id"])
                attr_counts[pid] = attr_counts.get(pid, 0) + 1

        return list(prods.data or []), cat_map, brand_map, var_map, img_map, sty_map, rm_map, attr_counts, active_offers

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

    def _to_summary(
        self,
        p: dict[str, Any],
        cat_map: dict[str, dict[str, Any]],
        brand_map: dict[str, dict[str, Any]],
        var_map: dict[str, list[dict[str, Any]]],
        img_map: dict[str, list[dict[str, Any]]],
        sty_map: dict[str, list[UUID]],
        rm_map: dict[str, list[str]],
    ) -> ProductSummaryResponse:
        pid = str(p["id"])
        cid = str(p["category_id"])
        bid = str(p["brand_id"]) if p.get("brand_id") else None
        p_vars = var_map.get(pid, [])
        p_imgs = sorted(img_map.get(pid, []), key=lambda i: (0 if i.get("image_role") == "primary" else 1, int(i.get("sort_order") or 0)))
        primary = p_imgs[0] if p_imgs else None
        return ProductSummaryResponse(
            id=UUID(pid),
            name=str(p["name"]),
            slug=str(p["slug"]),
            category_id=UUID(cid),
            category_name=str(cat_map.get(cid, {}).get("name") or "Unknown"),
            brand_id=UUID(bid) if bid else None,
            brand_name=str(brand_map.get(bid, {}).get("name")) if bid and bid in brand_map else None,
            manufacturer_model_number=p.get("manufacturer_model_number"),
            publication_status=p["publication_status"],
            variant_count=len(p_vars),
            active_variant_count=sum(1 for v in p_vars if bool(v.get("is_active", False))),
            primary_image_path=primary.get("storage_path") if primary else None,
            primary_image_alt=primary.get("alt_text") if primary else None,
            style_ids=sty_map.get(pid, []),
            room_types=sorted(rm_map.get(pid, [])),
            published_at=p.get("published_at"),
            archived_at=p.get("archived_at"),
            created_at=p["created_at"],
            updated_at=p["updated_at"],
        )

    async def list_products(
        self,
        *,
        page: int,
        limit: int,
        search: str | None,
        publication_status: str | None,
        category_id: UUID | None,
        brand_id: UUID | None,
        style_id: UUID | None,
        room_type: str | None,
        has_active_variant: bool | None,
        sort_by: ProductSortField,
        sort_order: SortOrder,
    ) -> ProductListResponse:
        prods, cat_map, brand_map, var_map, img_map, sty_map, rm_map, _, _ = await self._load_snapshot()
        summaries = [self._to_summary(p, cat_map, brand_map, var_map, img_map, sty_map, rm_map) for p in prods]
        sku_idx = {pid: {str(v.get("sku") or "").lower() for v in vs} for pid, vs in var_map.items()}
        stats = ProductStatsResponse(
            total_products=len(summaries),
            draft_products=sum(1 for s in summaries if s.publication_status == "draft"),
            published_products=sum(1 for s in summaries if s.publication_status == "published"),
            archived_products=sum(1 for s in summaries if s.publication_status == "archived"),
        )
        return filter_and_paginate_products(
            summaries,
            sku_idx,
            stats,
            page=page,
            limit=limit,
            search=search,
            publication_status=publication_status,
            category_id=category_id,
            brand_id=brand_id,
            style_id=style_id,
            room_type=room_type,
            has_active_variant=has_active_variant,
            sort_by=sort_by,
            sort_order=sort_order,
        )

    async def get_readiness(self, product_id: UUID) -> PublicationReadinessResponse:
        try:
            rpc_resp = await self._client.rpc("admin_check_product_readiness", {"p_product_id": str(product_id)}).execute()
        except Exception as exc:
            _logger.error("Readiness RPC failed (%s)", type(exc).__name__)
            raise _err(status.HTTP_503_SERVICE_UNAVAILABLE, "CATALOGUE_SERVICE_UNAVAILABLE", "Unable to check publication readiness.") from exc
        data = rpc_resp.data if isinstance(rpc_resp.data, dict) else {}
        if not data.get("found", False):
            raise _err(status.HTTP_404_NOT_FOUND, "PRODUCT_NOT_FOUND", "Product was not found.")
        return PublicationReadinessResponse(
            is_ready=bool(data.get("is_ready", False)),
            blocking_issues=[ReadinessIssue(**i) for i in (data.get("blocking_issues") or []) if isinstance(i, dict)],
            warnings=[ReadinessIssue(**w) for w in (data.get("warnings") or []) if isinstance(w, dict)],
            validation_policy_version=str(data.get("validation_policy_version") or PUBLICATION_POLICY_VERSION),
        )

    async def get_product(self, product_id: UUID) -> ProductDetailResponse:
        prods, cat_map, brand_map, var_map, img_map, sty_map, rm_map, attr_counts, active_offers = await self._load_snapshot()
        pid = str(product_id)
        match = next((p for p in prods if str(p.get("id")) == pid), None)
        if not match:
            raise _err(status.HTTP_404_NOT_FOUND, "PRODUCT_NOT_FOUND", "Furniture product was not found.")
        summary = self._to_summary(match, cat_map, brand_map, var_map, img_map, sty_map, rm_map)
        readiness = await self.get_readiness(product_id)
        variants = [VariantResponse(**v) for v in var_map.get(pid, [])]
        variants.sort(key=lambda v: (not v.is_default, v.variant_name.lower(), str(v.id)))
        return ProductDetailResponse(
            **summary.model_dump(),
            short_description=match.get("short_description"),
            description=match.get("description"),
            variants=variants,
            media_count=len(img_map.get(pid, [])),
            attribute_count=attr_counts.get(pid, 0),
            active_offer_count=active_offers.get(pid, 0),
            readiness=readiness,
        )

    async def create_product(self, *, actor_user_id: UUID, payload: ProductCreateRequest, request_id: str | None) -> ProductDetailResponse:
        rpc = await self._client.rpc("admin_create_furniture_product", {
            "p_actor_user_id": str(actor_user_id),
            "p_category_id": str(payload.category_id),
            "p_brand_id": str(payload.brand_id) if payload.brand_id else None,
            "p_name": payload.name,
            "p_slug": payload.slug,
            "p_short_description": payload.short_description,
            "p_description": payload.description,
            "p_manufacturer_model_number": payload.manufacturer_model_number,
            "p_request_id": request_id,
        }).execute()
        data = rpc.data if isinstance(rpc.data, dict) else {}
        if data.get("outcome") != "created":
            _map_outcome(str(data.get("outcome") or "error"), data.get("detail"))
        return await self.get_product(UUID(str(data["product"]["id"])))

    async def update_product(self, *, actor_user_id: UUID, product_id: UUID, payload: ProductUpdateRequest, request_id: str | None) -> ProductDetailResponse:
        fs = payload.model_fields_set
        rpc = await self._client.rpc("admin_update_furniture_product", {
            "p_actor_user_id": str(actor_user_id),
            "p_product_id": str(product_id),
            "p_expected_updated_at": payload.expected_updated_at.isoformat() if payload.expected_updated_at else None,
            "p_patch_name": "name" in fs, "p_name": payload.name,
            "p_patch_slug": "slug" in fs, "p_slug": payload.slug,
            "p_patch_category_id": "category_id" in fs, "p_category_id": str(payload.category_id) if payload.category_id else None,
            "p_patch_brand_id": "brand_id" in fs, "p_brand_id": str(payload.brand_id) if payload.brand_id else None,
            "p_patch_short_description": "short_description" in fs, "p_short_description": payload.short_description,
            "p_patch_description": "description" in fs, "p_description": payload.description,
            "p_patch_model_number": "manufacturer_model_number" in fs, "p_model_number": payload.manufacturer_model_number,
            "p_request_id": request_id,
        }).execute()
        data = rpc.data if isinstance(rpc.data, dict) else {}
        if data.get("outcome") != "updated":
            _map_outcome(str(data.get("outcome") or "error"), data.get("detail"))
        return await self.get_product(product_id)

    async def replace_classifications(self, *, actor_user_id: UUID, product_id: UUID, payload: ProductClassificationsRequest, request_id: str | None) -> ProductDetailResponse:
        rpc = await self._client.rpc("admin_replace_product_classifications", {
            "p_actor_user_id": str(actor_user_id),
            "p_product_id": str(product_id),
            "p_style_ids": [str(s) for s in payload.style_ids],
            "p_room_types": list(payload.room_types),
            "p_request_id": request_id,
        }).execute()
        data = rpc.data if isinstance(rpc.data, dict) else {}
        if data.get("outcome") != "updated":
            _map_outcome(str(data.get("outcome") or "error"), data.get("detail"))
        return await self.get_product(product_id)

    async def transition_status(self, *, actor_user_id: UUID, product_id: UUID, target_status: str, payload: ProductLifecycleRequest, request_id: str | None) -> ProductDetailResponse:
        rpc = await self._client.rpc("admin_transition_furniture_product_status", {
            "p_actor_user_id": str(actor_user_id),
            "p_product_id": str(product_id),
            "p_target_status": target_status,
            "p_expected_updated_at": payload.expected_updated_at.isoformat() if payload.expected_updated_at else None,
            "p_reason": payload.reason,
            "p_request_id": request_id,
        }).execute()
        data = rpc.data if isinstance(rpc.data, dict) else {}
        outcome = str(data.get("outcome") or "error")
        if outcome not in {"transitioned", "unchanged"}:
            _map_outcome(outcome, data.get("detail"))
        return await self.get_product(product_id)

    async def list_variants(self, product_id: UUID) -> list[VariantResponse]:
        detail = await self.get_product(product_id)
        return detail.variants

    async def get_variant(self, product_id: UUID, variant_id: UUID) -> VariantResponse:
        variants = await self.list_variants(product_id)
        for v in variants:
            if v.id == variant_id:
                return v
        raise _err(status.HTTP_404_NOT_FOUND, "VARIANT_NOT_FOUND", "Variant was not found for this product.")

    async def create_variant(self, *, actor_user_id: UUID, product_id: UUID, payload: VariantCreateRequest, request_id: str | None) -> VariantResponse:
        rpc = await self._client.rpc("admin_create_furniture_variant", {
            "p_actor_user_id": str(actor_user_id),
            "p_product_id": str(product_id),
            "p_sku": payload.sku,
            "p_variant_name": payload.variant_name,
            "p_is_default": payload.is_default,
            "p_manufacturer_variant_identifier": payload.manufacturer_variant_identifier,
            "p_color_name": payload.color_name,
            "p_color_hex": payload.color_hex,
            "p_width_mm": payload.width_mm,
            "p_depth_mm": payload.depth_mm,
            "p_height_mm": payload.height_mm,
            "p_weight_grams": payload.weight_grams,
            "p_is_active": payload.is_active,
            "p_request_id": request_id,
        }).execute()
        data = rpc.data if isinstance(rpc.data, dict) else {}
        if data.get("outcome") != "created":
            _map_outcome(str(data.get("outcome") or "error"), data.get("detail"))
        return VariantResponse(**data["variant"])

    async def update_variant(self, *, actor_user_id: UUID, product_id: UUID, variant_id: UUID, payload: VariantUpdateRequest, request_id: str | None) -> VariantResponse:
        fs = payload.model_fields_set
        rpc = await self._client.rpc("admin_update_furniture_variant", {
            "p_actor_user_id": str(actor_user_id),
            "p_product_id": str(product_id),
            "p_variant_id": str(variant_id),
            "p_expected_updated_at": payload.expected_updated_at.isoformat() if payload.expected_updated_at else None,
            "p_patch_sku": "sku" in fs, "p_sku": payload.sku,
            "p_patch_variant_name": "variant_name" in fs, "p_variant_name": payload.variant_name,
            "p_patch_is_default": "is_default" in fs, "p_is_default": payload.is_default,
            "p_patch_mfg_id": "manufacturer_variant_identifier" in fs, "p_mfg_id": payload.manufacturer_variant_identifier,
            "p_patch_color_name": "color_name" in fs, "p_color_name": payload.color_name,
            "p_patch_color_hex": "color_hex" in fs, "p_color_hex": payload.color_hex,
            "p_patch_width_mm": "width_mm" in fs, "p_width_mm": payload.width_mm,
            "p_patch_depth_mm": "depth_mm" in fs, "p_depth_mm": payload.depth_mm,
            "p_patch_height_mm": "height_mm" in fs, "p_height_mm": payload.height_mm,
            "p_patch_weight_grams": "weight_grams" in fs, "p_weight_grams": payload.weight_grams,
            "p_patch_is_active": "is_active" in fs, "p_is_active": payload.is_active,
            "p_request_id": request_id,
        }).execute()
        data = rpc.data if isinstance(rpc.data, dict) else {}
        if data.get("outcome") != "updated":
            _map_outcome(str(data.get("outcome") or "error"), data.get("detail"))
        return VariantResponse(**data["variant"])

    async def delete_variant(self, *, actor_user_id: UUID, product_id: UUID, variant_id: UUID, request_id: str | None) -> None:
        rpc = await self._client.rpc("admin_delete_furniture_variant", {
            "p_actor_user_id": str(actor_user_id),
            "p_product_id": str(product_id),
            "p_variant_id": str(variant_id),
            "p_request_id": request_id,
        }).execute()
        data = rpc.data if isinstance(rpc.data, dict) else {}
        if data.get("outcome") != "deleted":
            _map_outcome(str(data.get("outcome") or "error"), data.get("detail"))
