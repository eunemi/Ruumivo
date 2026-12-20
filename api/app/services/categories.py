"""Furniture Category & Subcategory service, tree enrichment, and RPC repository (PART 13.4)."""

from __future__ import annotations

from datetime import datetime
import math
from typing import Any, Protocol
from uuid import UUID

from fastapi import status
from supabase import AsyncClient

from app.core.errors import AppError
from app.core.logging import get_logger
from app.schemas.categories import (
    CategoryCreateRequest,
    CategoryLifecycleRequest,
    CategoryLifecycleResponse,
    CategoryListResponse,
    CategoryReorderRequest,
    CategoryReorderResponse,
    CategoryResponse,
    CategorySortField,
    CategoryStatsResponse,
    CategoryTreeNode,
    CategoryTreeResponse,
    CategoryUpdateRequest,
    SortOrder,
)

_logger = get_logger("ruumivo.api.categories")


def _no_store_error(status_code: int, code: str, message: str) -> AppError:
    return AppError(
        status_code=status_code,
        code=code,
        message=message,
        headers={"Cache-Control": "private, no-store"},
    )


def enrich_categories(
    raw_rows: list[dict[str, Any]],
    direct_product_counts: dict[str, int],
) -> tuple[dict[str, CategoryResponse], CategoryStatsResponse]:
    """Computes parent names, depths, effective visibility, and non-double-counted counts."""
    by_id: dict[str, dict[str, Any]] = {str(r["id"]): r for r in raw_rows if r.get("id")}
    children_map: dict[str, list[str]] = {}
    for cid, row in by_id.items():
        pid = str(row["parent_id"]) if row.get("parent_id") else None
        if pid and pid in by_id:
            children_map.setdefault(pid, []).append(cid)

    depth_cache: dict[str, int] = {}
    eff_active_cache: dict[str, bool] = {}
    subtree_count_cache: dict[str, int] = {}

    def _depth(cid: str, seen: set[str]) -> int:
        if cid in depth_cache:
            return depth_cache[cid]
        if cid in seen:
            return 1
        row = by_id[cid]
        pid = str(row["parent_id"]) if row.get("parent_id") else None
        d = 1 if (not pid or pid not in by_id) else min(1 + _depth(pid, seen | {cid}), 3)
        depth_cache[cid] = d
        return d

    def _eff_active(cid: str, seen: set[str]) -> bool:
        if cid in eff_active_cache:
            return eff_active_cache[cid]
        if cid in seen:
            return False
        row = by_id[cid]
        if not bool(row.get("is_active", False)):
            eff_active_cache[cid] = False
            return False
        pid = str(row["parent_id"]) if row.get("parent_id") else None
        res = True if (not pid or pid not in by_id) else _eff_active(pid, seen | {cid})
        eff_active_cache[cid] = res
        return res

    def _subtree_products(cid: str, seen: set[str]) -> int:
        if cid in subtree_count_cache:
            return subtree_count_cache[cid]
        if cid in seen:
            return 0
        total = int(direct_product_counts.get(cid, 0))
        for child_id in children_map.get(cid, []):
            total += _subtree_products(child_id, seen | {cid})
        subtree_count_cache[cid] = total
        return total

    enriched: dict[str, CategoryResponse] = {}
    total_root = 0
    total_sub = 0
    active_count = 0
    inactive_count = 0
    with_products = 0
    without_products = 0

    for cid, row in by_id.items():
        pid = str(row["parent_id"]) if row.get("parent_id") else None
        parent_row = by_id.get(pid) if pid else None
        direct_cnt = int(direct_product_counts.get(cid, 0))
        subtree_cnt = _subtree_products(cid, set())
        is_act = bool(row.get("is_active", False))

        if pid is None:
            total_root += 1
        else:
            total_sub += 1
        if is_act:
            active_count += 1
        else:
            inactive_count += 1
        if direct_cnt > 0:
            with_products += 1
        else:
            without_products += 1

        enriched[cid] = CategoryResponse(
            id=UUID(cid),
            parent_id=UUID(pid) if pid else None,
            parent_name=str(parent_row["name"]) if parent_row else None,
            name=str(row["name"]),
            slug=str(row["slug"]),
            description=row.get("description"),
            image_path=row.get("image_path"),
            sort_order=int(row.get("sort_order") or 0),
            is_active=is_act,
            effectively_active=_eff_active(cid, set()),
            depth=_depth(cid, set()),
            direct_product_count=direct_cnt,
            subtree_product_count=subtree_cnt,
            child_count=len(children_map.get(cid, [])),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    stats = CategoryStatsResponse(
        total_root_categories=total_root,
        total_subcategories=total_sub,
        active_categories=active_count,
        inactive_categories=inactive_count,
        categories_with_products=with_products,
        categories_without_products=without_products,
    )
    return enriched, stats


def build_category_tree(
    enriched: dict[str, CategoryResponse],
    *,
    search: str | None = None,
    is_active: bool | None = None,
) -> list[CategoryTreeNode]:
    """Builds a deterministic sorted tree, preserving ancestors for matching descendants."""
    q = search.strip().lower() if search and search.strip() else None

    def _matches(cat: CategoryResponse) -> bool:
        if is_active is not None and cat.is_active != is_active:
            return False
        if q and q not in cat.name.lower() and q not in cat.slug.lower():
            return False
        return True

    included: set[str] = set()
    if q is None and is_active is None:
        included = set(enriched.keys())
    else:
        for cid, cat in enriched.items():
            if _matches(cat):
                curr: str | None = cid
                guard = 0
                while curr and curr in enriched and guard < 6:
                    included.add(curr)
                    pid = enriched[curr].parent_id
                    curr = str(pid) if pid else None
                    guard += 1

    children_by_parent: dict[str | None, list[CategoryResponse]] = {}
    for cid in included:
        cat = enriched[cid]
        pk = str(cat.parent_id) if cat.parent_id else None
        children_by_parent.setdefault(pk, []).append(cat)

    for bucket in children_by_parent.values():
        bucket.sort(key=lambda c: (c.sort_order, c.name.lower(), str(c.id)))

    def _to_node(cat: CategoryResponse, seen: set[str]) -> CategoryTreeNode:
        cid = str(cat.id)
        if cid in seen:
            return CategoryTreeNode(**cat.model_dump(), children=[])
        child_nodes = [
            _to_node(ch, seen | {cid})
            for ch in children_by_parent.get(cid, [])
        ]
        return CategoryTreeNode(**cat.model_dump(), children=child_nodes)

    return [_to_node(root, set()) for root in children_by_parent.get(None, [])]


class CategoryBackend(Protocol):
    async def list_categories(
        self,
        *,
        page: int,
        limit: int,
        search: str | None,
        is_active: bool | None,
        parent_id: UUID | None,
        root_only: bool,
        sort_by: CategorySortField,
        sort_order: SortOrder,
    ) -> CategoryListResponse: ...

    async def get_tree(
        self,
        *,
        search: str | None,
        is_active: bool | None,
    ) -> CategoryTreeResponse: ...

    async def get_category(self, category_id: UUID) -> CategoryResponse: ...

    async def create_category(
        self,
        *,
        actor_user_id: UUID,
        payload: CategoryCreateRequest,
        request_id: str | None,
    ) -> CategoryResponse: ...

    async def update_category(
        self,
        *,
        actor_user_id: UUID,
        category_id: UUID,
        payload: CategoryUpdateRequest,
        request_id: str | None,
    ) -> CategoryResponse: ...

    async def set_category_active(
        self,
        *,
        actor_user_id: UUID,
        category_id: UUID,
        is_active: bool,
        payload: CategoryLifecycleRequest,
        request_id: str | None,
    ) -> CategoryLifecycleResponse: ...

    async def reorder_categories(
        self,
        *,
        actor_user_id: UUID,
        payload: CategoryReorderRequest,
        request_id: str | None,
    ) -> CategoryReorderResponse: ...


def _map_rpc_outcome(outcome: str, detail: str | None = None) -> None:
    if outcome == "forbidden":
        raise _no_store_error(
            status.HTTP_403_FORBIDDEN,
            "ADMIN_PERMISSION_DENIED",
            "You do not have permission to perform this category action.",
        )
    if outcome == "not_found":
        raise _no_store_error(
            status.HTTP_404_NOT_FOUND,
            "CATEGORY_NOT_FOUND",
            "Furniture category was not found.",
        )
    if outcome == "duplicate_slug":
        raise _no_store_error(
            status.HTTP_409_CONFLICT,
            "CATEGORY_SLUG_EXISTS",
            "A category with this URL slug already exists.",
        )
    if outcome == "conflict":
        raise _no_store_error(
            status.HTTP_409_CONFLICT,
            "CATEGORY_CONFLICT",
            "This category was modified by another administrator. Refresh and try again.",
        )
    if outcome in {"invalid_parent", "validation_failed", "invalid_reorder_set"}:
        raise _no_store_error(
            status.HTTP_400_BAD_REQUEST,
            "CATEGORY_VALIDATION_FAILED",
            detail or "Category request failed hierarchy or validation checks.",
        )


def filter_and_paginate_categories(
    enriched: dict[str, CategoryResponse],
    stats: CategoryStatsResponse,
    *,
    page: int,
    limit: int,
    search: str | None,
    is_active: bool | None,
    parent_id: UUID | None,
    root_only: bool,
    sort_by: CategorySortField,
    sort_order: SortOrder,
) -> CategoryListResponse:
    q = search.strip().lower() if search and search.strip() else None
    filtered: list[CategoryResponse] = []
    for cat in enriched.values():
        if is_active is not None and cat.is_active != is_active:
            continue
        if root_only and cat.parent_id is not None:
            continue
        if parent_id is not None and cat.parent_id != parent_id:
            continue
        if q and q not in cat.name.lower() and q not in cat.slug.lower():
            continue
        filtered.append(cat)

    reverse = sort_order == "desc"
    if sort_by == "name":
        filtered.sort(key=lambda c: (c.name.lower(), str(c.id)), reverse=reverse)
    elif sort_by == "created_at":
        filtered.sort(key=lambda c: (c.created_at, str(c.id)), reverse=reverse)
    elif sort_by == "updated_at":
        filtered.sort(key=lambda c: (c.updated_at, str(c.id)), reverse=reverse)
    else:
        filtered.sort(key=lambda c: (c.sort_order, c.name.lower(), str(c.id)), reverse=reverse)

    total = len(filtered)
    total_pages = math.ceil(total / limit) if total > 0 else 0
    offset = (page - 1) * limit
    items = filtered[offset : offset + limit]
    return CategoryListResponse(
        items=items,
        total=total,
        page=page,
        limit=limit,
        total_pages=total_pages,
        stats=stats,
    )


class SupabaseCategoryRepository:
    """Authoritative PostgreSQL repository using trusted RPCs for atomic category mutations."""

    def __init__(self, admin_client: AsyncClient) -> None:
        self._client = admin_client

    async def _load_all_enriched(self) -> tuple[dict[str, CategoryResponse], CategoryStatsResponse]:
        try:
            cat_resp = await (
                self._client.table("furniture_categories")
                .select("id, parent_id, name, slug, description, image_path, sort_order, is_active, created_at, updated_at")
                .order("sort_order")
                .order("name")
                .execute()
            )
            prod_resp = await (
                self._client.table("furniture_products")
                .select("category_id")
                .execute()
            )
        except Exception as exc:
            _logger.error("Failed loading furniture categories (%s)", type(exc).__name__)
            raise _no_store_error(
                status.HTTP_503_SERVICE_UNAVAILABLE,
                "CATALOGUE_SERVICE_UNAVAILABLE",
                "Category catalogue database is temporarily unavailable.",
            ) from exc

        raw_cats = cat_resp.data if isinstance(cat_resp.data, list) else []
        raw_prods = prod_resp.data if isinstance(prod_resp.data, list) else []
        counts: dict[str, int] = {}
        for p in raw_prods:
            if isinstance(p, dict) and p.get("category_id"):
                cid = str(p["category_id"])
                counts[cid] = counts.get(cid, 0) + 1
        return enrich_categories(raw_cats, counts)

    async def list_categories(
        self,
        *,
        page: int,
        limit: int,
        search: str | None,
        is_active: bool | None,
        parent_id: UUID | None,
        root_only: bool,
        sort_by: CategorySortField,
        sort_order: SortOrder,
    ) -> CategoryListResponse:
        enriched, stats = await self._load_all_enriched()
        return filter_and_paginate_categories(
            enriched,
            stats,
            page=page,
            limit=limit,
            search=search,
            is_active=is_active,
            parent_id=parent_id,
            root_only=root_only,
            sort_by=sort_by,
            sort_order=sort_order,
        )

    async def get_tree(
        self,
        *,
        search: str | None,
        is_active: bool | None,
    ) -> CategoryTreeResponse:
        enriched, stats = await self._load_all_enriched()
        roots = build_category_tree(enriched, search=search, is_active=is_active)
        return CategoryTreeResponse(roots=roots, stats=stats)

    async def get_category(self, category_id: UUID) -> CategoryResponse:
        enriched, _ = await self._load_all_enriched()
        cat = enriched.get(str(category_id))
        if cat is None:
            raise _no_store_error(
                status.HTTP_404_NOT_FOUND,
                "CATEGORY_NOT_FOUND",
                "Furniture category was not found.",
            )
        return cat

    async def create_category(
        self,
        *,
        actor_user_id: UUID,
        payload: CategoryCreateRequest,
        request_id: str | None,
    ) -> CategoryResponse:
        try:
            rpc_resp = await self._client.rpc(
                "admin_create_furniture_category",
                {
                    "p_actor_user_id": str(actor_user_id),
                    "p_name": payload.name,
                    "p_slug": payload.slug,
                    "p_description": payload.description,
                    "p_parent_id": str(payload.parent_id) if payload.parent_id else None,
                    "p_sort_order": payload.sort_order,
                    "p_is_active": payload.is_active,
                    "p_request_id": request_id,
                },
            ).execute()
        except Exception as exc:
            _logger.error("Create category RPC failed (%s)", type(exc).__name__)
            raise _no_store_error(
                status.HTTP_503_SERVICE_UNAVAILABLE,
                "CATALOGUE_SERVICE_UNAVAILABLE",
                "Unable to create category right now.",
            ) from exc

        data = rpc_resp.data if isinstance(rpc_resp.data, dict) else {}
        outcome = str(data.get("outcome") or "error")
        if outcome != "created":
            _map_rpc_outcome(outcome, data.get("detail"))
        created = data.get("category") or {}
        return await self.get_category(UUID(str(created["id"])))

    async def update_category(
        self,
        *,
        actor_user_id: UUID,
        category_id: UUID,
        payload: CategoryUpdateRequest,
        request_id: str | None,
    ) -> CategoryResponse:
        fields = payload.model_fields_set
        try:
            rpc_resp = await self._client.rpc(
                "admin_update_furniture_category",
                {
                    "p_actor_user_id": str(actor_user_id),
                    "p_category_id": str(category_id),
                    "p_expected_updated_at": (
                        payload.expected_updated_at.isoformat()
                        if payload.expected_updated_at
                        else None
                    ),
                    "p_patch_name": "name" in fields,
                    "p_name": payload.name,
                    "p_patch_slug": "slug" in fields,
                    "p_slug": payload.slug,
                    "p_patch_description": "description" in fields,
                    "p_description": payload.description,
                    "p_patch_parent_id": "parent_id" in fields,
                    "p_parent_id": str(payload.parent_id) if payload.parent_id else None,
                    "p_patch_sort_order": "sort_order" in fields,
                    "p_sort_order": payload.sort_order,
                    "p_patch_is_active": "is_active" in fields,
                    "p_is_active": payload.is_active,
                    "p_request_id": request_id,
                },
            ).execute()
        except Exception as exc:
            _logger.error("Update category RPC failed (%s)", type(exc).__name__)
            raise _no_store_error(
                status.HTTP_503_SERVICE_UNAVAILABLE,
                "CATALOGUE_SERVICE_UNAVAILABLE",
                "Unable to update category right now.",
            ) from exc

        data = rpc_resp.data if isinstance(rpc_resp.data, dict) else {}
        outcome = str(data.get("outcome") or "error")
        if outcome != "updated":
            _map_rpc_outcome(outcome, data.get("detail"))
        return await self.get_category(category_id)

    async def set_category_active(
        self,
        *,
        actor_user_id: UUID,
        category_id: UUID,
        is_active: bool,
        payload: CategoryLifecycleRequest,
        request_id: str | None,
    ) -> CategoryLifecycleResponse:
        try:
            rpc_resp = await self._client.rpc(
                "admin_set_furniture_category_active",
                {
                    "p_actor_user_id": str(actor_user_id),
                    "p_category_id": str(category_id),
                    "p_is_active": is_active,
                    "p_expected_updated_at": (
                        payload.expected_updated_at.isoformat()
                        if payload.expected_updated_at
                        else None
                    ),
                    "p_reason": payload.reason,
                    "p_request_id": request_id,
                },
            ).execute()
        except Exception as exc:
            _logger.error("Category lifecycle RPC failed (%s)", type(exc).__name__)
            raise _no_store_error(
                status.HTTP_503_SERVICE_UNAVAILABLE,
                "CATALOGUE_SERVICE_UNAVAILABLE",
                "Unable to change category status right now.",
            ) from exc

        data = rpc_resp.data if isinstance(rpc_resp.data, dict) else {}
        outcome = str(data.get("outcome") or "error")
        if outcome != "updated":
            _map_rpc_outcome(outcome, data.get("detail"))
        cat = await self.get_category(category_id)
        return CategoryLifecycleResponse(
            category=cat,
            affected_descendants=int(data.get("affected_descendants") or 0),
            affected_products=int(data.get("affected_products") or 0),
        )

    async def reorder_categories(
        self,
        *,
        actor_user_id: UUID,
        payload: CategoryReorderRequest,
        request_id: str | None,
    ) -> CategoryReorderResponse:
        try:
            rpc_resp = await self._client.rpc(
                "admin_reorder_furniture_categories",
                {
                    "p_actor_user_id": str(actor_user_id),
                    "p_parent_id": str(payload.parent_id) if payload.parent_id else None,
                    "p_ordered_ids": [str(i) for i in payload.ordered_ids],
                    "p_request_id": request_id,
                },
            ).execute()
        except Exception as exc:
            _logger.error("Category reorder RPC failed (%s)", type(exc).__name__)
            raise _no_store_error(
                status.HTTP_503_SERVICE_UNAVAILABLE,
                "CATALOGUE_SERVICE_UNAVAILABLE",
                "Unable to reorder categories right now.",
            ) from exc

        data = rpc_resp.data if isinstance(rpc_resp.data, dict) else {}
        outcome = str(data.get("outcome") or "error")
        if outcome != "reordered":
            _map_rpc_outcome(outcome, data.get("detail"))
        return CategoryReorderResponse(
            parent_id=payload.parent_id,
            reordered_count=int(data.get("count") or len(payload.ordered_ids)),
        )
