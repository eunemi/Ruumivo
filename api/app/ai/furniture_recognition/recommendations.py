"""Product Recommendations, Hotspot Anchors & Furnishing Summary Services (PART 13.13).

Reuses `PART 13.12` `FurnitureMatchRankingService` and `PART 13.9` `_Snapshot` eligibility
without duplicating scoring logic, invoking paid AI providers, or trusting client-submitted prices.
"""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from typing import Literal
from uuid import UUID

from fastapi import status
from pydantic import BaseModel, ConfigDict, Field

from app.ai.furniture_recognition.contracts import (
    RANKING_POLICY_VERSION,
    DetectedFurnitureObject,
    FurnitureRecognitionResult,
    NormalizedBoundingBox,
    RankedFurnitureMatch,
)
from app.ai.furniture_recognition.services import (
    CatalogueCandidateService,
    FurnitureMatchRankingService,
    FurnitureMatchingService,
)
from app.core.errors import AppError
from app.schemas.attributes_offers import (
    AvailabilityStatus,
    FreshnessState,
    SupportedCurrency,
)
from app.schemas.public_catalogue import PublicProductCard
from app.services.public_catalogue import _Snapshot

RECOMMENDATION_POLICY_VERSION = "rec-views-v1.0.0"

CLASSIFICATION_NOTE = (
    "Recommendations are similar products and catalogue alternatives matched via "
    "deterministic attribute compatibility — not exact identification of AI-generated "
    "furniture or image-embedding similarity."
)

EXCLUSIONS_NOTE = (
    "Estimated subtotal sums only selected, freshly observed eligible offers in the "
    "selected currency (one instance per recognized furniture object). Stale, unknown, "
    "or ineligible prices are excluded and mark the subtotal incomplete. Shipping, "
    "taxes, installation, labor, and unrecognized items are excluded; this is not a "
    "complete renovation cost and does not edit the AI-generated room image."
)

RecommendationView = Literal[
    "best_match",
    "budget_friendly",
    "similar_style",
    "similar_color",
    "available_products",
]

PriceIssueCode = Literal[
    "none",
    "unknown_price",
    "stale_price",
    "currency_mismatch",
    "ineligible_offer",
    "ineligible_product",
    "ineligible_variant",
    "unrecognized_object",
]

_VIEW_LABELS: dict[RecommendationView, str] = {
    "best_match": "Best Match",
    "budget_friendly": "Budget-Friendly Alternatives",
    "similar_style": "Similar Style",
    "similar_color": "Similar Color",
    "available_products": "Available Products",
}


class HotspotAnchor(BaseModel):
    """Normalized `[0, 1]` hotspot anchor derived strictly from a validated bounding box."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    object_id: str
    anchor_x: float = Field(ge=0.0, le=1.0)
    anchor_y: float = Field(ge=0.0, le=1.0)
    bounding_box: NormalizedBoundingBox


class RecommendationViewOption(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    view: RecommendationView
    label: str
    enabled: bool
    count: int = Field(ge=0)
    disabled_reason: str | None = None


class FurnitureObjectRecommendationItem(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    object: DetectedFurnitureObject
    hotspot: HotspotAnchor | None = None
    available_views: list[RecommendationViewOption] = Field(default_factory=list)
    active_view: RecommendationView = "best_match"
    matches: list[RankedFurnitureMatch] = Field(default_factory=list)
    has_suitable_match: bool
    no_match_reason: str | None = None
    classification_note: str = CLASSIFICATION_NOTE


class DesignFurnitureRecommendationsResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    design_id: UUID
    recognition_status: str
    source_image_identity: str
    currency: SupportedCurrency = "INR"
    max_budget: Decimal | None = None
    ranking_policy_version: str = RANKING_POLICY_VERSION
    recommendation_policy_version: str = RECOMMENDATION_POLICY_VERSION
    classification_note: str = CLASSIFICATION_NOTE
    object_count: int = Field(ge=0)
    objects_with_matches: int = Field(ge=0)
    objects_without_matches: int = Field(ge=0)
    items: list[FurnitureObjectRecommendationItem] = Field(default_factory=list)
    analysis_limitations: list[str] = Field(default_factory=list)


class FurnitureSelectionItemInput(BaseModel):
    """Untrusted client selection keys ONLY — never accepts prices, scores, or names."""

    model_config = ConfigDict(extra="forbid")

    object_id: str = Field(min_length=1, max_length=64)
    product_id: UUID
    variant_id: UUID
    retailer_offer_id: UUID | None = None


class DesignFurnishingSummaryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    currency: SupportedCurrency = "INR"
    max_budget: Decimal | None = Field(default=None, ge=Decimal("0"))
    selections: list[FurnitureSelectionItemInput] = Field(default_factory=list, max_length=50)


class ResolvedFurnishingSelection(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    object_id: str
    object_label: str | None = None
    eligible: bool
    ineligible_reason: str | None = None
    product_id: UUID
    product_slug: str | None = None
    product_name: str | None = None
    variant_id: UUID
    variant_name: str | None = None
    retailer_offer_id: UUID | None = None
    retailer_name: str | None = None
    currency: SupportedCurrency
    unit_price: Decimal | None = None
    price_freshness: FreshnessState | None = None
    availability_status: AvailabilityStatus | None = None
    availability_freshness: FreshnessState | None = None
    included_in_subtotal: bool
    price_issue: PriceIssueCode


class DesignFurnishingSummaryResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    design_id: UUID
    currency: SupportedCurrency
    max_budget: Decimal | None = None
    recognized_object_count: int = Field(ge=0)
    objects_with_matches_count: int = Field(ge=0)
    objects_without_matches_count: int = Field(ge=0)
    selected_count: int = Field(ge=0)
    priced_selection_count: int = Field(ge=0)
    unknown_or_stale_price_count: int = Field(ge=0)
    ineligible_selection_count: int = Field(ge=0)
    estimated_subtotal: Decimal = Field(ge=Decimal("0"))
    is_subtotal_incomplete: bool
    remaining_budget: Decimal | None = None
    is_over_budget: bool = False
    selections: list[ResolvedFurnishingSelection] = Field(default_factory=list)
    exclusions_note: str = EXCLUSIONS_NOTE


def compute_hotspot_anchor(obj: DetectedFurnitureObject) -> HotspotAnchor | None:
    """Computes a clamped center anchor strictly from a validated bounding box."""
    if obj.bounding_box is None:
        return None
    box = NormalizedBoundingBox.model_validate(obj.bounding_box.model_dump())
    ax = min(max(box.x + box.width / 2.0, 0.0), 1.0)
    ay = min(max(box.y + box.height / 2.0, 0.0), 1.0)
    return HotspotAnchor(
        object_id=obj.object_id,
        anchor_x=round(ax, 6),
        anchor_y=round(ay, 6),
        bounding_box=box,
    )


def _offer_for_match(
    snap: _Snapshot,
    match: RankedFurnitureMatch,
    *,
    currency: SupportedCurrency,
):
    if match.retailer_offer_id is None:
        return None
    pid = str(match.product.id)
    vid = str(match.variant_id)
    oid = str(match.retailer_offer_id)
    for rec in snap.offers_by_product.get(pid, ()):
        offer = rec.public_offer
        if str(offer.id) == oid and str(offer.variant_id) == vid and offer.currency == currency:
            return offer
    return None


def _has_explanation_match(match: RankedFurnitureMatch, factor: str) -> bool:
    return any(e.factor == factor and e.status == "matched" for e in match.explanations)


def _re_rank_matches(matches: list[RankedFurnitureMatch], *, limit: int) -> list[RankedFurnitureMatch]:
    return [
        m.model_copy(update={"rank": idx})
        for idx, m in enumerate(matches[:limit], start=1)
    ]


class FurnitureRecommendationService:
    """Builds eligible, multi-view product recommendations reusing PART 13.12 ranking."""

    @staticmethod
    def recommend_for_object(
        *,
        snap: _Snapshot,
        detected_obj: DetectedFurnitureObject,
        product_cards: dict[str, PublicProductCard],
        currency: SupportedCurrency = "INR",
        max_budget: Decimal | None = None,
        preferred_style_slugs: list[str] | None = None,
        view: RecommendationView = "best_match",
        max_candidates: int = 50,
        max_matches: int = 5,
    ) -> FurnitureObjectRecommendationItem:
        hotspot = compute_hotspot_anchor(detected_obj)

        # Pull full deduplicated candidate pool (bounded by max_candidates) so views stay accurate.
        pool = FurnitureMatchRankingService.rank_for_object(
            snap=snap,
            detected_obj=detected_obj,
            product_cards=product_cards,
            currency=currency,
            max_budget=max_budget,
            preferred_style_slugs=preferred_style_slugs,
            max_candidates=max_candidates,
            max_matches=min(max(max_candidates, max_matches), 20),
        )

        # Build view buckets strictly from supporting catalogue data (never fabricate/substitute).
        priced_pairs: list[tuple[Decimal, RankedFurnitureMatch]] = []
        style_matches: list[RankedFurnitureMatch] = []
        color_matches: list[RankedFurnitureMatch] = []
        available_matches: list[RankedFurnitureMatch] = []

        for m in pool:
            offer = _offer_for_match(snap, m, currency=currency)
            if offer is not None and offer.current_price is not None:
                if max_budget is None or offer.current_price <= max_budget:
                    priced_pairs.append((offer.current_price, m))
            if _has_explanation_match(m, "style"):
                style_matches.append(m)
            if _has_explanation_match(m, "color"):
                color_matches.append(m)
            if _has_explanation_match(m, "availability"):
                available_matches.append(m)

        priced_pairs.sort(key=lambda pair: (pair[0], -pair[1].compatibility_score, str(pair[1].product.id)))
        budget_friendly = [m for _, m in priced_pairs]

        buckets: dict[RecommendationView, tuple[list[RankedFurnitureMatch], str]] = {
            "best_match": (pool, "No eligible catalogue alternatives match this item."),
            "budget_friendly": (
                budget_friendly,
                f"No eligible {currency} priced offers found for this item.",
            ),
            "similar_style": (
                style_matches,
                "No eligible alternatives share recorded style tags with this item.",
            ),
            "similar_color": (
                color_matches,
                "No eligible alternatives match the detected color cues on the same variant.",
            ),
            "available_products": (
                available_matches,
                "No freshly verified in-stock or preorder offers found for this item.",
            ),
        }

        options: list[RecommendationViewOption] = []
        for view_key in (
            "best_match",
            "budget_friendly",
            "similar_style",
            "similar_color",
            "available_products",
        ):
            rows, reason = buckets[view_key]
            enabled = len(rows) > 0
            options.append(
                RecommendationViewOption(
                    view=view_key,
                    label=_VIEW_LABELS[view_key],
                    enabled=enabled,
                    count=len(rows),
                    disabled_reason=None if enabled else reason,
                )
            )

        selected_rows, empty_reason = buckets[view]
        ranked_selected = _re_rank_matches(selected_rows, limit=max_matches)
        has_suitable = len(ranked_selected) > 0

        if not has_suitable:
            if detected_obj.category_id is None:
                no_match_reason = (
                    "No approved catalogue category matched this recognized object."
                )
            elif len(pool) == 0:
                no_match_reason = (
                    "No published catalogue products currently meet eligibility and budget filters."
                )
            else:
                no_match_reason = empty_reason
        else:
            no_match_reason = None

        return FurnitureObjectRecommendationItem(
            object=detected_obj,
            hotspot=hotspot,
            available_views=options,
            active_view=view,
            matches=ranked_selected,
            has_suitable_match=has_suitable,
            no_match_reason=no_match_reason,
        )

    @staticmethod
    def recommend_for_design(
        *,
        snap: _Snapshot,
        recognition_result: FurnitureRecognitionResult,
        product_cards: dict[str, PublicProductCard],
        currency: SupportedCurrency = "INR",
        max_budget: Decimal | None = None,
        preferred_style_slugs: list[str] | None = None,
        view: RecommendationView = "best_match",
        max_candidates: int = 50,
        max_matches: int = 5,
    ) -> DesignFurnitureRecommendationsResponse:
        items = [
            FurnitureRecommendationService.recommend_for_object(
                snap=snap,
                detected_obj=obj,
                product_cards=product_cards,
                currency=currency,
                max_budget=max_budget,
                preferred_style_slugs=preferred_style_slugs,
                view=view,
                max_candidates=max_candidates,
                max_matches=max_matches,
            )
            for obj in recognition_result.detected_objects
        ]
        with_matches = sum(1 for item in items if item.has_suitable_match)
        return DesignFurnitureRecommendationsResponse(
            design_id=recognition_result.generated_design_id,
            recognition_status=recognition_result.recognition_status,
            source_image_identity=recognition_result.source_image_identity,
            currency=currency,
            max_budget=max_budget,
            object_count=len(items),
            objects_with_matches=with_matches,
            objects_without_matches=len(items) - with_matches,
            items=items,
            analysis_limitations=list(recognition_result.analysis_limitations),
        )


class DesignFurnishingSummaryService:
    """Read-only, Decimal-exact furnishing subtotal estimator (never trusts client prices)."""

    @staticmethod
    def estimate_summary(
        *,
        snap: _Snapshot,
        recognition_result: FurnitureRecognitionResult,
        product_cards: dict[str, PublicProductCard],
        payload: DesignFurnishingSummaryRequest,
        max_candidates: int = 50,
    ) -> DesignFurnishingSummaryResponse:
        objects_by_id = {obj.object_id: obj for obj in recognition_result.detected_objects}
        products_by_id = {str(p["id"]): p for p in snap.products}

        seen_object_ids: set[str] = set()
        for sel in payload.selections:
            if sel.object_id in seen_object_ids:
                raise AppError(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    code="DUPLICATE_OBJECT_SELECTION",
                    message=(
                        f"Only one selected catalogue alternative is allowed per "
                        f"recognized object ('{sel.object_id}')."
                    ),
                    headers={"Cache-Control": "private, no-store"},
                )
            seen_object_ids.add(sel.object_id)

        # Count how many recognized objects currently have at least one eligible match.
        with_matches_count = 0
        for obj in recognition_result.detected_objects:
            candidates = CatalogueCandidateService.retrieve_candidates(
                snap, obj, currency=payload.currency, max_candidates=max_candidates
            )
            eligible_here = False
            for prod, variant in candidates:
                pid = str(prod["id"])
                if pid not in product_cards:
                    continue
                if payload.max_budget is not None:
                    _, _, _, expl, _ = FurnitureMatchingService.score_candidate(
                        snap, obj, prod, variant, currency=payload.currency, max_budget=payload.max_budget
                    )
                    if any(e.factor == "budget" and "Exceeds" in e.detail for e in expl):
                        continue
                eligible_here = True
                break
            if eligible_here:
                with_matches_count += 1

        resolved: list[ResolvedFurnishingSelection] = []
        subtotal = Decimal("0.00")
        priced_count = 0
        unknown_or_stale_count = 0
        ineligible_count = 0

        for sel in payload.selections:
            obj = objects_by_id.get(sel.object_id)
            if obj is None:
                ineligible_count += 1
                resolved.append(
                    ResolvedFurnishingSelection(
                        object_id=sel.object_id,
                        eligible=False,
                        ineligible_reason="Recognized object does not belong to this design.",
                        product_id=sel.product_id,
                        variant_id=sel.variant_id,
                        retailer_offer_id=sel.retailer_offer_id,
                        currency=payload.currency,
                        included_in_subtotal=False,
                        price_issue="unrecognized_object",
                    )
                )
                continue

            pid = str(sel.product_id)
            vid = str(sel.variant_id)
            prod = products_by_id.get(pid)
            if prod is None or pid not in product_cards:
                ineligible_count += 1
                resolved.append(
                    ResolvedFurnishingSelection(
                        object_id=sel.object_id,
                        object_label=obj.object_label,
                        eligible=False,
                        ineligible_reason="Selected product is no longer published or eligible.",
                        product_id=sel.product_id,
                        variant_id=sel.variant_id,
                        retailer_offer_id=sel.retailer_offer_id,
                        currency=payload.currency,
                        included_in_subtotal=False,
                        price_issue="ineligible_product",
                    )
                )
                continue

            variant = next(
                (v for v in snap.variants_by_product.get(pid, ()) if str(v["id"]) == vid),
                None,
            )
            if variant is None:
                ineligible_count += 1
                resolved.append(
                    ResolvedFurnishingSelection(
                        object_id=sel.object_id,
                        object_label=obj.object_label,
                        eligible=False,
                        ineligible_reason="Selected variant does not belong to the product or is inactive.",
                        product_id=sel.product_id,
                        product_slug=str(prod.get("slug") or "") or None,
                        product_name=str(prod.get("name") or "") or None,
                        variant_id=sel.variant_id,
                        retailer_offer_id=sel.retailer_offer_id,
                        currency=payload.currency,
                        included_in_subtotal=False,
                        price_issue="ineligible_variant",
                    )
                )
                continue

            card = product_cards[pid]
            variant_name = str(variant.get("variant_name") or variant.get("color_name") or "Selected variant")
            product_offers_for_variant = [
                rec.public_offer
                for rec in snap.offers_by_product.get(pid, ())
                if str(rec.public_offer.variant_id) == vid
            ]

            chosen_offer = None
            if sel.retailer_offer_id is not None:
                chosen_offer = next(
                    (o for o in product_offers_for_variant if o.id == sel.retailer_offer_id),
                    None,
                )
                if chosen_offer is None:
                    ineligible_count += 1
                    resolved.append(
                        ResolvedFurnishingSelection(
                            object_id=sel.object_id,
                            object_label=obj.object_label,
                            eligible=False,
                            ineligible_reason="Selected retailer offer is no longer active, verified, or linked to this variant.",
                            product_id=sel.product_id,
                            product_slug=card.slug,
                            product_name=card.name,
                            variant_id=sel.variant_id,
                            variant_name=variant_name,
                            retailer_offer_id=sel.retailer_offer_id,
                            currency=payload.currency,
                            included_in_subtotal=False,
                            price_issue="ineligible_offer",
                        )
                    )
                    continue
                if chosen_offer.currency != payload.currency:
                    unknown_or_stale_count += 1
                    resolved.append(
                        ResolvedFurnishingSelection(
                            object_id=sel.object_id,
                            object_label=obj.object_label,
                            eligible=True,
                            ineligible_reason=f"Offer is in {chosen_offer.currency}, not {payload.currency}; excluded to avoid currency mixing.",
                            product_id=sel.product_id,
                            product_slug=card.slug,
                            product_name=card.name,
                            variant_id=sel.variant_id,
                            variant_name=variant_name,
                            retailer_offer_id=chosen_offer.id,
                            retailer_name=chosen_offer.retailer.name,
                            currency=payload.currency,
                            unit_price=None,
                            price_freshness=chosen_offer.price_freshness,
                            availability_status=chosen_offer.availability_status,
                            availability_freshness=chosen_offer.availability_freshness,
                            included_in_subtotal=False,
                            price_issue="currency_mismatch",
                        )
                    )
                    continue
            else:
                same_currency = [o for o in product_offers_for_variant if o.currency == payload.currency]
                same_currency.sort(
                    key=lambda o: (
                        0 if o.current_price is not None else 1,
                        0 if o.price_freshness == "fresh" else 1,
                        o.current_price if o.current_price is not None else Decimal("999999999999"),
                        str(o.id),
                    )
                )
                chosen_offer = same_currency[0] if same_currency else None

            if chosen_offer is None or chosen_offer.current_price is None:
                unknown_or_stale_count += 1
                resolved.append(
                    ResolvedFurnishingSelection(
                        object_id=sel.object_id,
                        object_label=obj.object_label,
                        eligible=True,
                        ineligible_reason=f"No eligible {payload.currency} price observation available.",
                        product_id=sel.product_id,
                        product_slug=card.slug,
                        product_name=card.name,
                        variant_id=sel.variant_id,
                        variant_name=variant_name,
                        retailer_offer_id=chosen_offer.id if chosen_offer else None,
                        retailer_name=chosen_offer.retailer.name if chosen_offer else None,
                        currency=payload.currency,
                        unit_price=None,
                        price_freshness=chosen_offer.price_freshness if chosen_offer else None,
                        availability_status=chosen_offer.availability_status if chosen_offer else None,
                        availability_freshness=chosen_offer.availability_freshness if chosen_offer else None,
                        included_in_subtotal=False,
                        price_issue="unknown_price",
                    )
                )
                continue

            unit_price = chosen_offer.current_price.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            if chosen_offer.price_freshness != "fresh":
                unknown_or_stale_count += 1
                resolved.append(
                    ResolvedFurnishingSelection(
                        object_id=sel.object_id,
                        object_label=obj.object_label,
                        eligible=True,
                        ineligible_reason="Observed price is stale; verify on retailer site before purchasing.",
                        product_id=sel.product_id,
                        product_slug=card.slug,
                        product_name=card.name,
                        variant_id=sel.variant_id,
                        variant_name=variant_name,
                        retailer_offer_id=chosen_offer.id,
                        retailer_name=chosen_offer.retailer.name,
                        currency=payload.currency,
                        unit_price=unit_price,
                        price_freshness=chosen_offer.price_freshness,
                        availability_status=chosen_offer.availability_status,
                        availability_freshness=chosen_offer.availability_freshness,
                        included_in_subtotal=False,
                        price_issue="stale_price",
                    )
                )
                continue

            subtotal = (subtotal + unit_price).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            priced_count += 1
            resolved.append(
                ResolvedFurnishingSelection(
                    object_id=sel.object_id,
                    object_label=obj.object_label,
                    eligible=True,
                    product_id=sel.product_id,
                    product_slug=card.slug,
                    product_name=card.name,
                    variant_id=sel.variant_id,
                    variant_name=variant_name,
                    retailer_offer_id=chosen_offer.id,
                    retailer_name=chosen_offer.retailer.name,
                    currency=payload.currency,
                    unit_price=unit_price,
                    price_freshness=chosen_offer.price_freshness,
                    availability_status=chosen_offer.availability_status,
                    availability_freshness=chosen_offer.availability_freshness,
                    included_in_subtotal=True,
                    price_issue="none",
                )
            )

        is_incomplete = unknown_or_stale_count > 0 or ineligible_count > 0
        remaining_budget: Decimal | None = None
        is_over_budget = False
        if payload.max_budget is not None:
            remaining_budget = (payload.max_budget - subtotal).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
            is_over_budget = remaining_budget < Decimal("0.00")

        total_objects = len(recognition_result.detected_objects)
        return DesignFurnishingSummaryResponse(
            design_id=recognition_result.generated_design_id,
            currency=payload.currency,
            max_budget=payload.max_budget,
            recognized_object_count=total_objects,
            objects_with_matches_count=with_matches_count,
            objects_without_matches_count=total_objects - with_matches_count,
            selected_count=len(resolved),
            priced_selection_count=priced_count,
            unknown_or_stale_price_count=unknown_or_stale_count,
            ineligible_selection_count=ineligible_count,
            estimated_subtotal=subtotal,
            is_subtotal_incomplete=is_incomplete,
            remaining_budget=remaining_budget,
            is_over_budget=is_over_budget,
            selections=resolved,
        )
