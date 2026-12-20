"""Service & Supabase repository for Attributes, Offers, and Observations (PART 13.7)."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
import math
from typing import Any, Protocol
from uuid import UUID

from fastapi import status
from supabase import AsyncClient

from app.core.errors import AppError
from app.schemas.attributes_offers import (
    AVAILABILITY_FRESHNESS_HOURS,
    PRICE_FRESHNESS_HOURS,
    AttributeDefinitionCreateRequest,
    AttributeDefinitionListResponse,
    AttributeDefinitionResponse,
    AttributeDefinitionUpdateRequest,
    AttributeValueResponse,
    AttributeValuesReplaceRequest,
    CategoryAttributesReplaceRequest,
    EffectiveCategoryAttributeResponse,
    OfferLifecycleRequest,
    OfferObservationResponse,
    RetailerOfferCreateRequest,
    RetailerOfferListResponse,
    RetailerOfferResponse,
    RetailerOfferUpdateRequest,
    classify_freshness,
    compute_verified_discount,
)
from app.schemas.catalogue import validate_retailer_destination_url


def _err(status_code: int, code: str, message: str) -> AppError:
    return AppError(
        status_code=status_code,
        code=code,
        message=message,
        headers={"Cache-Control": "private, no-store"},
    )


def _map_attr_offer_outcome(outcome: str, detail: str | None = None) -> None:
    if outcome == "forbidden":
        raise _err(status.HTTP_403_FORBIDDEN, "ADMIN_PERMISSION_DENIED", "You do not have permission for this action.")
    if outcome == "not_found":
        raise _err(status.HTTP_404_NOT_FOUND, "RESOURCE_NOT_FOUND", "Requested attribute, category, product, variant, or offer was not found.")
    if outcome == "invalid_variant":
        raise _err(status.HTTP_404_NOT_FOUND, "VARIANT_NOT_FOUND", "Variant was not found for this product.")
    if outcome == "invalid_retailer":
        raise _err(status.HTTP_400_BAD_REQUEST, "INVALID_RETAILER", "Retailer is missing or inactive.")
    if outcome == "duplicate_code":
        raise _err(status.HTTP_409_CONFLICT, "ATTRIBUTE_CODE_EXISTS", "An attribute definition with this code already exists.")
    if outcome == "duplicate_offer":
        raise _err(status.HTTP_409_CONFLICT, "OFFER_ALREADY_EXISTS", "An offer with this retailer and external identifier already exists.")
    if outcome == "option_in_use":
        raise _err(status.HTTP_409_CONFLICT, "ATTRIBUTE_OPTION_IN_USE", detail or "Cannot remove an option referenced by existing values.")
    if outcome == "published_integrity_violation":
        raise _err(status.HTTP_409_CONFLICT, "PUBLISHED_INTEGRITY_VIOLATION", "Change would invalidate required specifications on a published product.")
    if outcome == "stale_observation":
        raise _err(status.HTTP_409_CONFLICT, "STALE_OBSERVATION", detail or "Observation timestamp is older than current authoritative value.")
    if outcome == "conflict":
        raise _err(status.HTTP_409_CONFLICT, "CONFLICT", "Record was modified concurrently. Refresh and retry.")
    if outcome in {"invalid_reference", "validation_failed"}:
        raise _err(status.HTTP_400_BAD_REQUEST, "VALIDATION_FAILED", detail or "Invalid attribute or offer payload.")


def enrich_offer_row(
    row: dict[str, Any],
    *,
    product_id: UUID | None = None,
    product_name: str | None = None,
    variant_name: str | None = None,
    retailer_name: str | None = None,
    now: datetime | None = None,
) -> RetailerOfferResponse:
    cp = Decimal(str(row["current_price"])) if row.get("current_price") is not None else None
    rp = Decimal(str(row["reference_price"])) if row.get("reference_price") is not None else None
    d_amt, d_pct = compute_verified_discount(
        current_price=cp,
        reference_price=rp,
        reference_price_type=row.get("reference_price_type"),
    )
    p_obs = _parse_dt(row.get("price_observed_at"))
    a_obs = _parse_dt(row.get("availability_observed_at"))
    return RetailerOfferResponse(
        id=UUID(str(row["id"])),
        variant_id=UUID(str(row["variant_id"])),
        product_id=product_id,
        product_name=product_name,
        variant_name=variant_name,
        retailer_id=UUID(str(row["retailer_id"])),
        retailer_name=retailer_name,
        external_product_identifier=str(row["external_product_identifier"]),
        product_url=str(row["product_url"]),
        currency=row["currency"],
        current_price=cp,
        reference_price=rp,
        reference_price_type=row.get("reference_price_type"),
        discount_amount=d_amt,
        discount_percentage=d_pct,
        availability_status=row["availability_status"],
        offer_status=row["offer_status"],
        price_observed_at=p_obs,
        availability_observed_at=a_obs,
        price_freshness=classify_freshness(p_obs, max_age_hours=PRICE_FRESHNESS_HOURS, now=now),
        availability_freshness=classify_freshness(a_obs, max_age_hours=AVAILABILITY_FRESHNESS_HOURS, now=now),
        price_source_reference=row.get("price_source_reference"),
        availability_source_reference=row.get("availability_source_reference"),
        created_at=_parse_dt(row["created_at"]) or datetime.now(),
        updated_at=_parse_dt(row["updated_at"]) or datetime.now(),
    )


def _parse_dt(raw: Any) -> datetime | None:
    if raw is None:
        return None
    if isinstance(raw, datetime):
        return raw
    return datetime.fromisoformat(str(raw).replace("Z", "+00:00"))


class AttributesOffersBackend(Protocol):
    async def list_attributes(self, *, page: int, limit: int, search: str | None, data_type: str | None, is_active: bool | None) -> AttributeDefinitionListResponse: ...
    async def get_attribute(self, attribute_id: UUID) -> AttributeDefinitionResponse: ...
    async def create_attribute(self, *, actor_user_id: UUID, payload: AttributeDefinitionCreateRequest, request_id: str | None) -> AttributeDefinitionResponse: ...
    async def update_attribute(self, *, actor_user_id: UUID, attribute_id: UUID, payload: AttributeDefinitionUpdateRequest, request_id: str | None) -> AttributeDefinitionResponse: ...
    async def get_category_attributes(self, category_id: UUID) -> list[EffectiveCategoryAttributeResponse]: ...
    async def replace_category_attributes(self, *, actor_user_id: UUID, category_id: UUID, payload: CategoryAttributesReplaceRequest, request_id: str | None) -> list[EffectiveCategoryAttributeResponse]: ...
    async def get_product_attributes(self, product_id: UUID) -> list[AttributeValueResponse]: ...
    async def replace_product_attributes(self, *, actor_user_id: UUID, product_id: UUID, payload: AttributeValuesReplaceRequest, request_id: str | None) -> list[AttributeValueResponse]: ...
    async def get_variant_attributes(self, product_id: UUID, variant_id: UUID) -> list[AttributeValueResponse]: ...
    async def replace_variant_attributes(self, *, actor_user_id: UUID, product_id: UUID, variant_id: UUID, payload: AttributeValuesReplaceRequest, request_id: str | None) -> list[AttributeValueResponse]: ...
    async def list_variant_offers(self, product_id: UUID, variant_id: UUID) -> list[RetailerOfferResponse]: ...
    async def list_offers(self, *, page: int, limit: int, search: str | None, retailer_id: UUID | None, currency: str | None, availability_status: str | None, offer_status: str | None, freshness: str | None) -> RetailerOfferListResponse: ...
    async def get_offer(self, offer_id: UUID) -> RetailerOfferResponse: ...
    async def get_offer_observations(self, offer_id: UUID) -> list[OfferObservationResponse]: ...
    async def create_offer(self, *, actor_user_id: UUID, product_id: UUID, variant_id: UUID, payload: RetailerOfferCreateRequest, request_id: str | None) -> RetailerOfferResponse: ...
    async def update_offer(self, *, actor_user_id: UUID, offer_id: UUID, payload: RetailerOfferUpdateRequest, request_id: str | None) -> RetailerOfferResponse: ...
    async def transition_offer_status(self, *, actor_user_id: UUID, offer_id: UUID, target_status: str, payload: OfferLifecycleRequest, request_id: str | None) -> RetailerOfferResponse: ...


class SupabaseAttributesOffersRepository:
    def __init__(self, admin_client: AsyncClient) -> None:
        self._client = admin_client

    async def list_attributes(self, *, page: int, limit: int, search: str | None, data_type: str | None, is_active: bool | None) -> AttributeDefinitionListResponse:
        res = await self._client.table("furniture_attribute_definitions").select("*").order("sort_order").order("name").execute()
        rows = [r for r in (res.data or []) if isinstance(r, dict)]
        q = search.strip().lower() if search and search.strip() else None
        filtered = [
            r for r in rows
            if (not data_type or r.get("data_type") == data_type)
            and (is_active is None or bool(r.get("is_active", False)) == is_active)
            and (not q or q in str(r.get("name") or "").lower() or q in str(r.get("code") or "").lower())
        ]
        total = len(filtered)
        total_pages = math.ceil(total / limit) if total else 0
        offset = (page - 1) * limit
        return AttributeDefinitionListResponse(
            items=[AttributeDefinitionResponse(**r) for r in filtered[offset : offset + limit]],
            total=total,
            page=page,
            limit=limit,
            total_pages=total_pages,
        )

    async def get_attribute(self, attribute_id: UUID) -> AttributeDefinitionResponse:
        res = await self._client.table("furniture_attribute_definitions").select("*").eq("id", str(attribute_id)).execute()
        if not res.data:
            _map_attr_offer_outcome("not_found")
        return AttributeDefinitionResponse(**res.data[0])

    async def create_attribute(self, *, actor_user_id: UUID, payload: AttributeDefinitionCreateRequest, request_id: str | None) -> AttributeDefinitionResponse:
        rpc = await self._client.rpc("admin_create_attribute_definition", {
            "p_actor_user_id": str(actor_user_id),
            "p_code": payload.code,
            "p_name": payload.name,
            "p_description": payload.description,
            "p_data_type": payload.data_type,
            "p_unit": payload.unit,
            "p_scope": payload.scope,
            "p_allowed_options": payload.allowed_options,
            "p_validation_rules": payload.validation_rules,
            "p_is_filterable": payload.is_filterable,
            "p_sort_order": payload.sort_order,
            "p_request_id": request_id,
        }).execute()
        data = rpc.data if isinstance(rpc.data, dict) else {}
        if data.get("outcome") != "created":
            _map_attr_offer_outcome(str(data.get("outcome") or "error"), data.get("detail"))
        return AttributeDefinitionResponse(**data["attribute"])

    async def update_attribute(self, *, actor_user_id: UUID, attribute_id: UUID, payload: AttributeDefinitionUpdateRequest, request_id: str | None) -> AttributeDefinitionResponse:
        fs = payload.model_fields_set
        rpc = await self._client.rpc("admin_update_attribute_definition", {
            "p_actor_user_id": str(actor_user_id),
            "p_attribute_id": str(attribute_id),
            "p_patch_name": "name" in fs, "p_name": payload.name,
            "p_patch_description": "description" in fs, "p_description": payload.description,
            "p_patch_unit": "unit" in fs, "p_unit": payload.unit,
            "p_patch_allowed_options": "allowed_options" in fs, "p_allowed_options": payload.allowed_options,
            "p_patch_validation_rules": "validation_rules" in fs, "p_validation_rules": payload.validation_rules,
            "p_patch_is_filterable": "is_filterable" in fs, "p_is_filterable": payload.is_filterable,
            "p_patch_is_active": "is_active" in fs, "p_is_active": payload.is_active,
            "p_patch_sort_order": "sort_order" in fs, "p_sort_order": payload.sort_order,
            "p_request_id": request_id,
        }).execute()
        data = rpc.data if isinstance(rpc.data, dict) else {}
        if data.get("outcome") != "updated":
            _map_attr_offer_outcome(str(data.get("outcome") or "error"), data.get("detail"))
        return AttributeDefinitionResponse(**data["attribute"])

    async def get_category_attributes(self, category_id: UUID) -> list[EffectiveCategoryAttributeResponse]:
        rpc = await self._client.rpc("get_effective_category_attributes", {"p_category_id": str(category_id)}).execute()
        defs_res = await self._client.table("furniture_attribute_definitions").select("*").execute()
        defs_map = {str(r["id"]): AttributeDefinitionResponse(**r) for r in (defs_res.data or []) if isinstance(r, dict)}
        out: list[EffectiveCategoryAttributeResponse] = []
        for r in (rpc.data or []):
            if isinstance(r, dict) and str(r.get("attribute_id")) in defs_map:
                out.append(EffectiveCategoryAttributeResponse(
                    attribute_id=UUID(str(r["attribute_id"])),
                    source_category_id=UUID(str(r["source_category_id"])),
                    is_inherited=bool(r.get("is_inherited", False)),
                    is_required=bool(r.get("is_required", False)),
                    sort_order=int(r.get("sort_order") or 0),
                    definition=defs_map[str(r["attribute_id"])],
                ))
        return out

    async def replace_category_attributes(self, *, actor_user_id: UUID, category_id: UUID, payload: CategoryAttributesReplaceRequest, request_id: str | None) -> list[EffectiveCategoryAttributeResponse]:
        rpc = await self._client.rpc("admin_replace_category_attributes", {
            "p_actor_user_id": str(actor_user_id),
            "p_category_id": str(category_id),
            "p_items": [{"attribute_id": str(i.attribute_id), "is_required": i.is_required, "sort_order": i.sort_order} for i in payload.items],
            "p_request_id": request_id,
        }).execute()
        data = rpc.data if isinstance(rpc.data, dict) else {}
        if data.get("outcome") != "updated":
            _map_attr_offer_outcome(str(data.get("outcome") or "error"), data.get("detail"))
        return await self.get_category_attributes(category_id)

    async def get_product_attributes(self, product_id: UUID) -> list[AttributeValueResponse]:
        res = await self._client.table("furniture_product_attribute_values").select("*").eq("product_id", str(product_id)).execute()
        return [AttributeValueResponse(**{k: r.get(k) for k in AttributeValueResponse.model_fields}) for r in (res.data or []) if isinstance(r, dict)]

    async def replace_product_attributes(self, *, actor_user_id: UUID, product_id: UUID, payload: AttributeValuesReplaceRequest, request_id: str | None) -> list[AttributeValueResponse]:
        rpc = await self._client.rpc("admin_replace_product_attributes", {
            "p_actor_user_id": str(actor_user_id),
            "p_product_id": str(product_id),
            "p_values": [v.model_dump(mode="json", exclude_none=True) for v in payload.values],
            "p_request_id": request_id,
        }).execute()
        data = rpc.data if isinstance(rpc.data, dict) else {}
        if data.get("outcome") != "updated":
            _map_attr_offer_outcome(str(data.get("outcome") or "error"), data.get("detail"))
        return await self.get_product_attributes(product_id)

    async def get_variant_attributes(self, product_id: UUID, variant_id: UUID) -> list[AttributeValueResponse]:
        chk = await self._client.table("furniture_product_variants").select("id").eq("id", str(variant_id)).eq("product_id", str(product_id)).execute()
        if not chk.data:
            _map_attr_offer_outcome("invalid_variant")
        res = await self._client.table("furniture_variant_attribute_values").select("*").eq("variant_id", str(variant_id)).execute()
        return [AttributeValueResponse(**{k: r.get(k) for k in AttributeValueResponse.model_fields}) for r in (res.data or []) if isinstance(r, dict)]

    async def replace_variant_attributes(self, *, actor_user_id: UUID, product_id: UUID, variant_id: UUID, payload: AttributeValuesReplaceRequest, request_id: str | None) -> list[AttributeValueResponse]:
        rpc = await self._client.rpc("admin_replace_variant_attributes", {
            "p_actor_user_id": str(actor_user_id),
            "p_product_id": str(product_id),
            "p_variant_id": str(variant_id),
            "p_values": [v.model_dump(mode="json", exclude_none=True) for v in payload.values],
            "p_request_id": request_id,
        }).execute()
        data = rpc.data if isinstance(rpc.data, dict) else {}
        if data.get("outcome") != "updated":
            _map_attr_offer_outcome(str(data.get("outcome") or "error"), data.get("detail"))
        return await self.get_variant_attributes(product_id, variant_id)

    async def _load_offer_joins(self) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
        prods = await self._client.table("furniture_products").select("id, name").execute()
        vars_r = await self._client.table("furniture_product_variants").select("id, product_id, variant_name").execute()
        rets = await self._client.table("furniture_retailers").select("id, name, approved_hosts, is_active").execute()
        return (
            {str(r["id"]): r for r in (prods.data or []) if isinstance(r, dict)},
            {str(r["id"]): r for r in (vars_r.data or []) if isinstance(r, dict)},
            {str(r["id"]): r for r in (rets.data or []) if isinstance(r, dict)},
        )

    async def list_variant_offers(self, product_id: UUID, variant_id: UUID) -> list[RetailerOfferResponse]:
        pmap, vmap, rmap = await self._load_offer_joins()
        v = vmap.get(str(variant_id))
        if not v or str(v.get("product_id")) != str(product_id):
            _map_attr_offer_outcome("invalid_variant")
        res = await self._client.table("furniture_retailer_offers").select("*").eq("variant_id", str(variant_id)).order("updated_at", desc=True).execute()
        return [
            enrich_offer_row(
                r,
                product_id=product_id,
                product_name=str(pmap.get(str(product_id), {}).get("name") or ""),
                variant_name=str(v.get("variant_name") or "") if v else None,
                retailer_name=str(rmap.get(str(r.get("retailer_id")), {}).get("name") or ""),
            )
            for r in (res.data or []) if isinstance(r, dict)
        ]

    async def list_offers(self, *, page: int, limit: int, search: str | None, retailer_id: UUID | None, currency: str | None, availability_status: str | None, offer_status: str | None, freshness: str | None) -> RetailerOfferListResponse:
        pmap, vmap, rmap = await self._load_offer_joins()
        res = await self._client.table("furniture_retailer_offers").select("*").order("updated_at", desc=True).execute()
        enriched: list[RetailerOfferResponse] = []
        for r in (res.data or []):
            if not isinstance(r, dict):
                continue
            v = vmap.get(str(r.get("variant_id")), {})
            pid_s = str(v["product_id"]) if v.get("product_id") else None
            enriched.append(enrich_offer_row(
                r,
                product_id=UUID(pid_s) if pid_s else None,
                product_name=str(pmap.get(pid_s, {}).get("name") or "") if pid_s else None,
                variant_name=str(v.get("variant_name") or "") if v else None,
                retailer_name=str(rmap.get(str(r.get("retailer_id")), {}).get("name") or ""),
            ))
        q = search.strip().lower() if search and search.strip() else None
        filtered = [
            o for o in enriched
            if (not retailer_id or o.retailer_id == retailer_id)
            and (not currency or o.currency == currency)
            and (not availability_status or o.availability_status == availability_status)
            and (not offer_status or o.offer_status == offer_status)
            and (not freshness or o.price_freshness == freshness)
            and (not q or q in (o.product_name or "").lower() or q in (o.variant_name or "").lower() or q in o.external_product_identifier.lower())
        ]
        total = len(filtered)
        total_pages = math.ceil(total / limit) if total else 0
        offset = (page - 1) * limit
        return RetailerOfferListResponse(items=filtered[offset : offset + limit], total=total, page=page, limit=limit, total_pages=total_pages)

    async def get_offer(self, offer_id: UUID) -> RetailerOfferResponse:
        pmap, vmap, rmap = await self._load_offer_joins()
        res = await self._client.table("furniture_retailer_offers").select("*").eq("id", str(offer_id)).execute()
        if not res.data:
            _map_attr_offer_outcome("not_found")
        r = res.data[0]
        v = vmap.get(str(r.get("variant_id")), {})
        pid_s = str(v["product_id"]) if v.get("product_id") else None
        return enrich_offer_row(
            r,
            product_id=UUID(pid_s) if pid_s else None,
            product_name=str(pmap.get(pid_s, {}).get("name") or "") if pid_s else None,
            variant_name=str(v.get("variant_name") or "") if v else None,
            retailer_name=str(rmap.get(str(r.get("retailer_id")), {}).get("name") or ""),
        )

    async def get_offer_observations(self, offer_id: UUID) -> list[OfferObservationResponse]:
        res = await self._client.table("furniture_offer_observations").select("*").eq("offer_id", str(offer_id)).order("observed_at", desc=True).limit(100).execute()
        return [OfferObservationResponse(**r) for r in (res.data or []) if isinstance(r, dict)]

    async def create_offer(self, *, actor_user_id: UUID, product_id: UUID, variant_id: UUID, payload: RetailerOfferCreateRequest, request_id: str | None) -> RetailerOfferResponse:
        ret = await self._client.table("furniture_retailers").select("approved_hosts, is_active").eq("id", str(payload.retailer_id)).execute()
        if not ret.data or not bool(ret.data[0].get("is_active", False)):
            _map_attr_offer_outcome("invalid_retailer")
        try:
            validate_retailer_destination_url(payload.product_url, list(ret.data[0].get("approved_hosts") or []))
        except ValueError as exc:
            raise _err(status.HTTP_400_BAD_REQUEST, "INVALID_RETAILER_URL", str(exc)) from exc

        rpc = await self._client.rpc("admin_create_retailer_offer", {
            "p_actor_user_id": str(actor_user_id),
            "p_product_id": str(product_id),
            "p_variant_id": str(variant_id),
            "p_retailer_id": str(payload.retailer_id),
            "p_external_product_identifier": payload.external_product_identifier,
            "p_product_url": payload.product_url,
            "p_currency": payload.currency,
            "p_current_price": str(payload.current_price) if payload.current_price is not None else None,
            "p_reference_price": str(payload.reference_price) if payload.reference_price is not None else None,
            "p_reference_price_type": payload.reference_price_type,
            "p_availability_status": payload.availability_status,
            "p_price_observed_at": payload.price_observed_at.isoformat() if payload.price_observed_at else None,
            "p_availability_observed_at": payload.availability_observed_at.isoformat() if payload.availability_observed_at else None,
            "p_price_source_reference": payload.price_source_reference,
            "p_availability_source_reference": payload.availability_source_reference,
            "p_request_id": request_id,
        }).execute()
        data = rpc.data if isinstance(rpc.data, dict) else {}
        if data.get("outcome") != "created":
            _map_attr_offer_outcome(str(data.get("outcome") or "error"), data.get("detail"))
        return await self.get_offer(UUID(str(data["offer"]["id"])))

    async def update_offer(self, *, actor_user_id: UUID, offer_id: UUID, payload: RetailerOfferUpdateRequest, request_id: str | None) -> RetailerOfferResponse:
        fs = payload.model_fields_set
        if "product_url" in fs and payload.product_url is not None:
            existing = await self.get_offer(offer_id)
            ret = await self._client.table("furniture_retailers").select("approved_hosts").eq("id", str(existing.retailer_id)).execute()
            hosts = list(ret.data[0].get("approved_hosts") or []) if ret.data else []
            try:
                validate_retailer_destination_url(payload.product_url, hosts)
            except ValueError as exc:
                raise _err(status.HTTP_400_BAD_REQUEST, "INVALID_RETAILER_URL", str(exc)) from exc

        rpc = await self._client.rpc("admin_update_retailer_offer", {
            "p_actor_user_id": str(actor_user_id),
            "p_offer_id": str(offer_id),
            "p_expected_updated_at": payload.expected_updated_at.isoformat() if payload.expected_updated_at else None,
            "p_patch_url": "product_url" in fs, "p_product_url": payload.product_url,
            "p_patch_currency": "currency" in fs, "p_currency": payload.currency,
            "p_patch_price": "current_price" in fs,
            "p_current_price": str(payload.current_price) if payload.current_price is not None else None,
            "p_price_observed_at": payload.price_observed_at.isoformat() if payload.price_observed_at else None,
            "p_price_source_reference": payload.price_source_reference,
            "p_patch_ref_price": "reference_price" in fs or "reference_price_type" in fs,
            "p_reference_price": str(payload.reference_price) if payload.reference_price is not None else None,
            "p_reference_price_type": payload.reference_price_type,
            "p_patch_availability": "availability_status" in fs,
            "p_availability_status": payload.availability_status,
            "p_availability_observed_at": payload.availability_observed_at.isoformat() if payload.availability_observed_at else None,
            "p_availability_source_reference": payload.availability_source_reference,
            "p_request_id": request_id,
        }).execute()
        data = rpc.data if isinstance(rpc.data, dict) else {}
        if data.get("outcome") != "updated":
            _map_attr_offer_outcome(str(data.get("outcome") or "error"), data.get("detail"))
        return await self.get_offer(offer_id)

    async def transition_offer_status(self, *, actor_user_id: UUID, offer_id: UUID, target_status: str, payload: OfferLifecycleRequest, request_id: str | None) -> RetailerOfferResponse:
        rpc = await self._client.rpc("admin_transition_retailer_offer_status", {
            "p_actor_user_id": str(actor_user_id),
            "p_offer_id": str(offer_id),
            "p_target_status": target_status,
            "p_expected_updated_at": payload.expected_updated_at.isoformat() if payload.expected_updated_at else None,
            "p_reason": payload.reason,
            "p_request_id": request_id,
        }).execute()
        data = rpc.data if isinstance(rpc.data, dict) else {}
        if data.get("outcome") not in {"transitioned", "unchanged"}:
            _map_attr_offer_outcome(str(data.get("outcome") or "error"), data.get("detail"))
        return await self.get_offer(offer_id)
