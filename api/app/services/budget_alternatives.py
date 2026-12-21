"""Intelligent Budget-Based Furniture Alternatives & Optimization Engine (PART 14.8).

Deterministic catalogue-only recommendation engine reusing:
  - `CatalogueCandidateService` / `collect_active_descendant_ids` / `is_category_effectively_active`
  - `FurnitureMatchingService` & `RANKING_POLICY_VERSION` provenance
  - `ProductPriceSummaryService` for single-currency sanity checks (never mixing currencies)
  - `RoomBudgetService` & `BudgetCalculationService` (authoritative Decimal math)
  - `RetailerUrlValidator` & `APPROVAL_RIGHTS_STATUSES` (fail-closed eligibility)

Service classes:
  - `FurnitureCompatibilityService`
  - `PotentialSavingsService`
  - `BudgetRecommendationRankingService`
  - `BudgetOptimizationService`
  - `BudgetAlternativeService`

Zero paid AI requests. Never modifies AI-generated room designs or guarantees physical fit.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any
from uuid import UUID

from fastapi import status

from app.ai.furniture_recognition.contracts import (
    RANKING_POLICY_VERSION as BASE_MATCHING_POLICY_VERSION,
)
from app.core.errors import AppError
from app.schemas.attributes_offers import (
    AVAILABILITY_FRESHNESS_HOURS,
    PRICE_FRESHNESS_HOURS,
    ProductPriceSummaryService,
    classify_freshness,
)
from app.schemas.budget import (
    MONEY_QUANT,
    BudgetAllocationResponse,
    BudgetItemResponse,
    BudgetPlanResponse,
    BudgetSummaryResponse,
)
from app.schemas.budget_alternatives import (
    BUDGET_ALTERNATIVE_POLICY_VERSION,
    BUDGET_OPTIMIZATION_POLICY_VERSION,
    DEFAULT_ALTERNATIVES_LIMIT,
    DEFAULT_RANKING_WEIGHTS,
    MAX_ALTERNATIVES_LIMIT,
    MAX_CANDIDATES_PER_ITEM,
    MAX_OPTIMIZATION_ITEMS,
    AlternativeApplyRequest,
    AlternativeApplyResponse,
    AlternativeBudgetImpact,
    AlternativeExplanation,
    AlternativeKind,
    AlternativePreviewRequest,
    AlternativePreviewResponse,
    AlternativeQueryFilters,
    BudgetAlternativeCandidate,
    BudgetAlternativesResponse,
    OptimizationApplyRequest,
    OptimizationApplyResponse,
    OptimizationCategoryImpact,
    OptimizationPreviewRequest,
    OptimizationPreviewResponse,
    OptimizationSubstitutionProposal,
    RecommendationMode,
)
from app.schemas.media import APPROVAL_RIGHTS_STATUSES
from app.schemas.public_catalogue import (
    PublicBrandRef,
    PublicCategoryRef,
    PublicMediaAsset,
    PublicProductCard,
    PublicRetailerOfferSummary,
)
from app.schemas.rooms import SupportedCurrency
from app.services.budget_planner import (
    BudgetCalculationService,
    BudgetValidationService,
    CatalogueOfferLookup,
    RoomBudgetService,
)
from app.services.public_catalogue import (
    _EligibleOfferRecord,
    _Snapshot,
    collect_active_descendant_ids,
    format_attribute_value,
    is_category_effectively_active,
)
from app.services.retailer_urls import RetailerUrlValidator

ZERO = Decimal("0.00")
ONE = Decimal("1.0000")
HUNDRED = Decimal("100.00")
SCORE_QUANT = Decimal("0.0001")
_ELIGIBLE_AVAIL = frozenset({"in_stock", "preorder"})


def _q(val: Decimal) -> Decimal:
    return val.quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)


def _qs(val: Decimal) -> Decimal:
    return val.quantize(SCORE_QUANT, rounding=ROUND_HALF_UP)


def _headers() -> dict[str, str]:
    return {"Cache-Control": "private, no-store"}


@dataclass(frozen=True, slots=True)
class ReferenceFurnitureProfile:
    """Variant-scoped compatibility reference extracted strictly from the current item."""

    product_id: UUID | None
    variant_id: UUID | None
    category_id: UUID
    room_type: str | None
    style_slugs: frozenset[str]
    color_tokens: frozenset[str]
    material_tokens: frozenset[str]
    finish_tokens: frozenset[str]
    shape_tokens: frozenset[str]
    width_mm: int | None
    depth_mm: int | None
    height_mm: int | None


@dataclass(frozen=True, slots=True)
class EvaluatedCandidate:
    product: dict[str, Any]
    variant: dict[str, Any]
    offer: _EligibleOfferRecord
    alternative_kind: AlternativeKind
    image: PublicMediaAsset | None
    compatibility_score: Decimal
    evidence_coverage: Decimal
    affordability_score: Decimal
    style_score: Decimal
    material_score: Decimal
    rank_score: Decimal
    explanations: list[AlternativeExplanation]
    budget_impact: AlternativeBudgetImpact
    requires_dimension_verification: bool
    requires_price_confirmation: bool
    disclaimers: list[str]


def _extract_attr_tokens(
    snap: _Snapshot,
    *,
    product_id: str,
    variant_id: str,
) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    """Extracts material, finish, and shape tokens strictly for ONE `(product, variant)`."""
    materials: set[str] = set()
    finishes: set[str] = set()
    shapes: set[str] = set()

    def _consume(row: dict[str, Any]) -> None:
        defn = snap.attr_defs.get(str(row.get("attribute_id") or ""))
        if not defn:
            return
        code = str(defn.get("code") or defn.get("name") or "").lower()
        disp = format_attribute_value(defn, row)
        if not disp:
            return
        norm = disp.strip().lower()
        if "finish" in code:
            finishes.add(norm)
        elif "material" in code or "fabric" in code or "wood" in code or "upholstery" in code:
            materials.add(norm)
        elif "shape" in code or "silhouette" in code:
            shapes.add(norm)
        else:
            # Keep unstructured material/finish hints only when explicitly tagged by code.
            return

    for r in snap.prod_attrs_by_product.get(product_id, ()):
        _consume(r)
    for r in snap.var_attrs_by_variant.get(variant_id, ()):
        _consume(r)
    return frozenset(materials), frozenset(finishes), frozenset(shapes)


def _positive_dim(raw: Any) -> int | None:
    if raw is None or isinstance(raw, bool):
        return None
    try:
        v = int(raw)
        return v if v > 0 else None
    except (TypeError, ValueError):
        return None


def _tokenize_color(raw: Any) -> frozenset[str]:
    if not isinstance(raw, str):
        return frozenset()
    cleaned = raw.strip().lower()
    if not cleaned:
        return frozenset()
    parts = {cleaned}
    for tok in cleaned.replace("/", " ").replace("-", " ").split():
        if len(tok) >= 3:
            parts.add(tok)
    return frozenset(parts)


class FurnitureCompatibilityService:
    """Enforces fail-closed candidate eligibility & variant-scoped compatibility rules."""

    @staticmethod
    def build_reference_profile(
        snap: _Snapshot,
        *,
        item: BudgetItemResponse,
        room_type: str | None,
        preferred_style_slugs: list[str] | None = None,
    ) -> ReferenceFurnitureProfile:
        styles: set[str] = {s.strip().lower() for s in (preferred_style_slugs or []) if s.strip()}
        colors: set[str] = set()
        materials: set[str] = set()
        finishes: set[str] = set()
        shapes: set[str] = set()
        w = d = h = None

        if item.product_id is not None and item.variant_id is not None:
            pid = str(item.product_id)
            vid = str(item.variant_id)
            for s in snap.styles_by_product.get(pid, ()):
                slug = str(s.get("slug") or "").strip().lower()
                if slug:
                    styles.add(slug)
            matched_var = next(
                (v for v in snap.variants_by_product.get(pid, ()) if str(v.get("id")) == vid),
                None,
            )
            if matched_var is not None:
                colors.update(_tokenize_color(matched_var.get("color_name")))
                w = _positive_dim(matched_var.get("width_mm"))
                d = _positive_dim(matched_var.get("depth_mm"))
                h = _positive_dim(matched_var.get("height_mm"))
            m, f, sh = _extract_attr_tokens(snap, product_id=pid, variant_id=vid)
            materials.update(m)
            finishes.update(f)
            shapes.update(sh)

        return ReferenceFurnitureProfile(
            product_id=item.product_id,
            variant_id=item.variant_id,
            category_id=item.category_id,
            room_type=room_type,
            style_slugs=frozenset(styles),
            color_tokens=frozenset(colors),
            material_tokens=frozenset(materials),
            finish_tokens=frozenset(finishes),
            shape_tokens=frozenset(shapes),
            width_mm=w,
            depth_mm=d,
            height_mm=h,
        )

    @staticmethod
    def has_approved_media(
        snap: _Snapshot,
        *,
        product_id: str,
        variant_id: str,
    ) -> bool:
        for img in snap.images_by_product.get(product_id, ()):
            if not bool(img.get("is_public_eligible", False)):
                continue
            if img.get("media_status") != "ready":
                continue
            if img.get("rights_status") not in APPROVAL_RIGHTS_STATUSES:
                continue
            img_vid = img.get("variant_id")
            if img_vid is not None and str(img_vid) != variant_id:
                continue
            return True
        return False

    @staticmethod
    def is_eligible_offer(
        snap: _Snapshot,
        *,
        offer_rec: _EligibleOfferRecord,
        variant_id: str,
        currency: SupportedCurrency,
    ) -> bool:
        ev = offer_rec.price_eval
        pub = offer_rec.public_offer
        if ev.offer_status != "active":
            return False
        if str(pub.variant_id) != variant_id or str(ev.variant_id) != variant_id:
            return False
        if pub.currency != currency or ev.currency != currency:
            return False
        if pub.current_price is None or pub.current_price < ZERO:
            return False
        if pub.availability_status not in _ELIGIBLE_AVAIL:
            return False
        rid = str(pub.retailer.id)
        retailer = snap.active_retailers.get(rid)
        if not retailer or not bool(retailer.get("is_active", False)):
            return False
        domains = snap.domains_by_retailer.get(rid)
        if not domains:
            return False
        try:
            RetailerUrlValidator.validate_url(
                pub.product_url,
                retailer_is_active=True,
                domains=domains,
            )
        except ValueError:
            return False
        return True

    @staticmethod
    def retrieve_eligible_candidates(
        snap: _Snapshot,
        *,
        ref: ReferenceFurnitureProfile,
        currency: SupportedCurrency,
        include_same_product_variants: bool = True,
        max_candidates: int = MAX_CANDIDATES_PER_ITEM,
    ) -> tuple[list[tuple[dict[str, Any], dict[str, Any], _EligibleOfferRecord, AlternativeKind]], int]:
        """Returns bounded `(product, variant, best_eligible_offer, alternative_kind)` tuples."""
        cat_str = str(ref.category_id)
        if cat_str not in snap.active_cats or not is_category_effectively_active(cat_str, snap.active_cats):
            return [], 0
        allowed_cats = collect_active_descendant_ids(cat_str, snap.active_cats)
        cap = max(1, min(max_candidates, MAX_CANDIDATES_PER_ITEM))

        total_evaluated = 0
        out: list[tuple[dict[str, Any], dict[str, Any], _EligibleOfferRecord, AlternativeKind]] = []
        now = snap.now

        for prod in snap.products:
            # 1. Published product & effectively active compatible category.
            if "publication_status" in prod and prod.get("publication_status") != "published":
                continue
            p_cat = str(prod.get("category_id") or "")
            if p_cat not in allowed_cats or not is_category_effectively_active(p_cat, snap.active_cats):
                continue

            pid = str(prod["id"])
            is_same_product = ref.product_id is not None and pid == str(ref.product_id)
            if is_same_product and not include_same_product_variants:
                continue

            # Room-type filter applies only when product explicitly lists room types.
            p_rooms = snap.rooms_by_product.get(pid)
            if ref.room_type and p_rooms and ref.room_type not in p_rooms:
                continue

            for variant in snap.variants_by_product.get(pid, ()):
                if total_evaluated >= cap:
                    return out, total_evaluated
                total_evaluated += 1

                if "is_active" in variant and not bool(variant.get("is_active", False)):
                    continue
                vid = str(variant["id"])
                # Exclude the currently selected variant when recommending replacements.
                if ref.variant_id is not None and vid == str(ref.variant_id):
                    continue

                # Require approved, ready product media usable for this variant.
                if not FurnitureCompatibilityService.has_approved_media(
                    snap, product_id=pid, variant_id=vid
                ):
                    continue

                # Same-variant, same-currency eligible offers only (reusing ProductPriceSummaryService).
                eligible_recs = [
                    rec
                    for rec in snap.offers_by_product.get(pid, ())
                    if FurnitureCompatibilityService.is_eligible_offer(
                        snap, offer_rec=rec, variant_id=vid, currency=currency
                    )
                ]
                if not eligible_recs:
                    continue

                # Multi-offer same-currency summary check (ensures non-mixed currency min price).
                summaries = ProductPriceSummaryService.summarize(
                    [r.price_eval for r in eligible_recs], now=now
                )
                if not summaries or summaries[0].minimum_eligible_price is None:
                    continue

                # Deterministically pick the best single offer for THIS variant:
                # lowest known price, then fresh price, then fresh availability, then offer id.
                eligible_recs.sort(
                    key=lambda r: (
                        r.public_offer.current_price if r.public_offer.current_price is not None else Decimal("999999999999"),
                        0 if classify_freshness(r.public_offer.price_observed_at, max_age_hours=PRICE_FRESHNESS_HOURS, now=now) == "fresh" else 1,
                        0 if classify_freshness(r.public_offer.availability_observed_at, max_age_hours=AVAILABILITY_FRESHNESS_HOURS, now=now) == "fresh" else 1,
                        str(r.public_offer.id),
                    )
                )
                kind: AlternativeKind = "alternative_variant" if is_same_product else "different_product"
                out.append((prod, variant, eligible_recs[0], kind))
        return out, total_evaluated


class PotentialSavingsService:
    """Authoritative Decimal-only replacement savings & budget impact calculator."""

    @staticmethod
    def compute_impact(
        *,
        plan: BudgetPlanResponse,
        summary: BudgetSummaryResponse,
        item: BudgetItemResponse,
        alternative_unit_price: Decimal,
    ) -> AlternativeBudgetImpact:
        qty = item.quantity
        alt_unit = _q(alternative_unit_price)
        alt_line = _q(alt_unit * Decimal(qty))

        cur_unit = _q(item.estimated_unit_price) if item.estimated_unit_price is not None else None
        cur_line = _q(cur_unit * Decimal(qty)) if cur_unit is not None else None

        savings: Decimal | None = None
        savings_pct: Decimal | None = None
        if cur_line is not None:
            savings = _q(cur_line - alt_line)
            if cur_line > ZERO:
                savings_pct = _q((savings / cur_line) * HUNDRED)

        # Replacement removes current item's planned contribution before adding alternative.
        current_proj = _q(summary.projected_total_expenditure)
        if item.expense_status == "planned":
            baseline_contribution = cur_line if cur_line is not None else ZERO
            proj_after = _q(current_proj - baseline_contribution + alt_line)
        else:
            proj_after = current_proj

        rem_after = _q(plan.total_budget - proj_after)
        rem_after_cont = _q(plan.total_budget - plan.contingency_amount - proj_after)

        cat_sum = next((c for c in summary.categories if c.category_id == item.category_id), None)
        cat_alloc = _q(cat_sum.allocated_amount) if cat_sum is not None else ZERO
        cur_cat_proj = _q(cat_sum.projected_expenditure) if cat_sum is not None else ZERO
        if item.expense_status == "planned":
            cat_base = cur_line if cur_line is not None else ZERO
            proj_cat = _q(cur_cat_proj - cat_base + alt_line)
        else:
            proj_cat = cur_cat_proj
        proj_cat_rem = _q(cat_alloc - proj_cat)

        other_unpriced = summary.unpriced_item_count
        if item.expense_status == "planned" and cur_line is None and other_unpriced > 0:
            other_unpriced -= 1
        is_complete = other_unpriced == 0

        fits_cat: bool | None = (proj_cat <= cat_alloc) if cat_alloc > ZERO else None
        fits_room = proj_after <= plan.total_budget
        fits_after_cont = proj_after <= (plan.total_budget - plan.contingency_amount)

        completeness_note = None
        if not is_complete:
            completeness_note = (
                f"Projected totals remain incomplete because {other_unpriced} other active "
                "item(s) lack recorded prices."
            )

        return AlternativeBudgetImpact(
            quantity=qty,
            current_unit_price=cur_unit,
            current_line_estimate=cur_line,
            alternative_unit_price=alt_unit,
            alternative_line_estimate=alt_line,
            potential_savings=savings,
            potential_savings_percentage=savings_pct,
            current_projected_expenditure=current_proj,
            projected_expenditure_after_replacement=proj_after,
            projected_remaining_budget=rem_after,
            projected_remaining_after_contingency=rem_after_cont,
            current_category_projected=cur_cat_proj,
            projected_category_expenditure=proj_cat,
            category_allocation=cat_alloc,
            projected_category_remaining=proj_cat_rem,
            fits_category_allocation=fits_cat,
            fits_room_budget=fits_room,
            fits_spendable_after_contingency=fits_after_cont,
            is_projection_complete=is_complete,
            completeness_note=completeness_note,
        )


class BudgetRecommendationRankingService:
    """Versioned deterministic ranking with separate evidence coverage & grounded explanations."""

    @staticmethod
    def evaluate_and_rank(
        *,
        snap: _Snapshot,
        plan: BudgetPlanResponse,
        summary: BudgetSummaryResponse,
        item: BudgetItemResponse,
        ref: ReferenceFurnitureProfile,
        candidates: list[tuple[dict[str, Any], dict[str, Any], _EligibleOfferRecord, AlternativeKind]],
        product_cards: dict[str, PublicProductCard],
        filters: AlternativeQueryFilters,
    ) -> list[EvaluatedCandidate]:
        evaluated: list[EvaluatedCandidate] = []
        now = snap.now

        for prod, variant, offer_rec, alt_kind in candidates:
            pid = str(prod["id"])
            vid = str(variant["id"])
            pub = offer_rec.public_offer
            if pub.current_price is None:
                continue
            unit_price = _q(pub.current_price)

            impact = PotentialSavingsService.compute_impact(
                plan=plan,
                summary=summary,
                item=item,
                alternative_unit_price=unit_price,
            )

            # Strict user filters (never silently relaxed).
            if filters.max_item_price is not None and unit_price > filters.max_item_price:
                continue
            if filters.only_lower_price:
                if impact.potential_savings is None or impact.potential_savings <= ZERO:
                    continue
            if filters.desired_savings is not None:
                if impact.potential_savings is None or impact.potential_savings < filters.desired_savings:
                    continue
            if filters.max_spending_limit is not None:
                if impact.projected_expenditure_after_replacement > filters.max_spending_limit:
                    continue
            if filters.mode == "within_category_budget" and impact.fits_category_allocation is not True:
                continue
            if filters.mode == "within_room_budget" and not impact.fits_room_budget:
                continue

            explanations: list[AlternativeExplanation] = [
                AlternativeExplanation(
                    factor="category",
                    status="matched",
                    detail="Compatible active furniture category.",
                )
            ]
            if alt_kind == "alternative_variant":
                explanations.append(
                    AlternativeExplanation(
                        factor="variant",
                        status="matched",
                        detail="Alternative variant of the same product.",
                    )
                )

            weighted_hits = Decimal("0")
            evidenced_weight = Decimal("0")

            # 1. Style compatibility (25%)
            p_styles = {str(s.get("slug") or "").lower() for s in snap.styles_by_product.get(pid, ())}
            style_score = Decimal("0")
            if ref.style_slugs and p_styles:
                evidenced_weight += DEFAULT_RANKING_WEIGHTS["style"]
                overlap = sorted(ref.style_slugs & p_styles)
                if overlap:
                    style_score = Decimal("1")
                    weighted_hits += DEFAULT_RANKING_WEIGHTS["style"]
                    explanations.append(
                        AlternativeExplanation(
                            factor="style",
                            status="matched",
                            detail=f"Matches your selected interior style ({', '.join(overlap)}).",
                        )
                    )
                else:
                    explanations.append(
                        AlternativeExplanation(
                            factor="style",
                            status="warning",
                            detail="Catalogue style tags differ from the selected style.",
                        )
                    )
            else:
                explanations.append(
                    AlternativeExplanation(
                        factor="style",
                        status="missing",
                        detail="Style compatibility attribute unavailable.",
                    )
                )

            # 2. Material & finish compatibility (20%) — strictly same variant
            c_mat, c_fin, _c_shape = _extract_attr_tokens(snap, product_id=pid, variant_id=vid)
            ref_mf = ref.material_tokens | ref.finish_tokens
            cand_mf = c_mat | c_fin
            material_score = Decimal("0")
            if ref_mf and cand_mf:
                evidenced_weight += DEFAULT_RANKING_WEIGHTS["material_finish"]
                hits = sorted(ref_mf & cand_mf)
                if hits:
                    material_score = _qs(Decimal(len(hits)) / Decimal(len(ref_mf)))
                    weighted_hits += DEFAULT_RANKING_WEIGHTS["material_finish"] * material_score
                    explanations.append(
                        AlternativeExplanation(
                            factor="material_finish",
                            status="matched" if material_score == Decimal("1") else "partial",
                            detail=f"Similar catalogue-listed material/finish ({', '.join(hits)}).",
                        )
                    )
                else:
                    explanations.append(
                        AlternativeExplanation(
                            factor="material_finish",
                            status="warning",
                            detail="Catalogue-listed materials/finishes differ from current item.",
                        )
                    )
            else:
                explanations.append(
                    AlternativeExplanation(
                        factor="material_finish",
                        status="missing",
                        detail="Material or finish attribute requires verification.",
                    )
                )

            # 3. Color compatibility (15%) — strictly same variant
            cand_colors = _tokenize_color(variant.get("color_name"))
            if ref.color_tokens and cand_colors:
                evidenced_weight += DEFAULT_RANKING_WEIGHTS["color"]
                overlap_c = sorted(ref.color_tokens & cand_colors)
                if overlap_c:
                    weighted_hits += DEFAULT_RANKING_WEIGHTS["color"]
                    explanations.append(
                        AlternativeExplanation(
                            factor="color",
                            status="matched",
                            detail=f"Matches variant color ({variant.get('color_name')}).",
                        )
                    )
                else:
                    explanations.append(
                        AlternativeExplanation(
                            factor="color",
                            status="warning",
                            detail=f"Variant color is {variant.get('color_name')}.",
                        )
                    )
            else:
                explanations.append(
                    AlternativeExplanation(
                        factor="color",
                        status="missing",
                        detail="Color evidence unavailable.",
                    )
                )

            # 4. Affordability & potential savings (25%)
            afford_score = Decimal("0")
            evidenced_weight += DEFAULT_RANKING_WEIGHTS["affordability"]
            if impact.potential_savings is not None and impact.current_line_estimate and impact.current_line_estimate > ZERO:
                if impact.potential_savings > ZERO:
                    ratio = min(Decimal("1"), impact.potential_savings / impact.current_line_estimate)
                    afford_score = _qs(Decimal("0.6") + Decimal("0.4") * ratio)
                    explanations.append(
                        AlternativeExplanation(
                            factor="affordability",
                            status="matched",
                            detail=(
                                f"Lower recorded price ({plan.currency} {impact.potential_savings} "
                                f"potential savings for qty {item.quantity})."
                            ),
                        )
                    )
                elif impact.potential_savings == ZERO:
                    afford_score = Decimal("0.4000")
                    explanations.append(
                        AlternativeExplanation(
                            factor="affordability",
                            status="partial",
                            detail="Same recorded line estimate as current item.",
                        )
                    )
                else:
                    afford_score = Decimal("0.1000")
                    explanations.append(
                        AlternativeExplanation(
                            factor="affordability",
                            status="warning",
                            detail=(
                                f"Higher recorded price (+{plan.currency} {abs(impact.potential_savings)} "
                                f"for qty {item.quantity})."
                            ),
                        )
                    )
            elif impact.fits_room_budget:
                afford_score = Decimal("0.5000")
                explanations.append(
                    AlternativeExplanation(
                        factor="affordability",
                        status="partial",
                        detail="Known price fits within room budget (baseline price unavailable or zero).",
                    )
                )
            else:
                afford_score = Decimal("0.0000")
                explanations.append(
                    AlternativeExplanation(
                        factor="affordability",
                        status="warning",
                        detail="Recorded price exceeds remaining room budget.",
                    )
                )
            weighted_hits += DEFAULT_RANKING_WEIGHTS["affordability"] * afford_score

            if impact.fits_category_allocation is True:
                explanations.append(
                    AlternativeExplanation(
                        factor="category_budget",
                        status="matched",
                        detail="Within your remaining category allocation.",
                    )
                )
            elif impact.fits_category_allocation is False:
                explanations.append(
                    AlternativeExplanation(
                        factor="category_budget",
                        status="warning",
                        detail="Exceeds your category allocation after replacement.",
                    )
                )

            if impact.fits_room_budget:
                explanations.append(
                    AlternativeExplanation(
                        factor="room_budget",
                        status="matched",
                        detail="Within your overall room budget after replacement.",
                    )
                )
            else:
                explanations.append(
                    AlternativeExplanation(
                        factor="room_budget",
                        status="warning",
                        detail="Exceeds your overall room budget after replacement.",
                    )
                )

            # 5. Dimensions compatibility (10%) — never guarantees physical room fit!
            cw = _positive_dim(variant.get("width_mm"))
            cd = _positive_dim(variant.get("depth_mm"))
            ch = _positive_dim(variant.get("height_mm"))
            dims_req_verify = True
            if ref.width_mm and cw and ref.depth_mm and cd:
                evidenced_weight += DEFAULT_RANKING_WEIGHTS["dimensions"]
                w_diff = abs(Decimal(cw - ref.width_mm)) / Decimal(ref.width_mm)
                d_diff = abs(Decimal(cd - ref.depth_mm)) / Decimal(ref.depth_mm)
                if w_diff <= Decimal("0.15") and d_diff <= Decimal("0.15"):
                    weighted_hits += DEFAULT_RANKING_WEIGHTS["dimensions"]
                    dims_req_verify = False
                    explanations.append(
                        AlternativeExplanation(
                            factor="dimensions",
                            status="partial",
                            detail="Recorded width/depth are close to current variant; verify physical room fit before purchase.",
                        )
                    )
                else:
                    explanations.append(
                        AlternativeExplanation(
                            factor="dimensions",
                            status="warning",
                            detail="Dimensions differ significantly from current variant; dimensions require verification.",
                        )
                    )
            else:
                explanations.append(
                    AlternativeExplanation(
                        factor="dimensions",
                        status="missing",
                        detail="Dimensions require verification.",
                    )
                )

            # 6. Availability & price freshness (5%)
            p_fresh = classify_freshness(
                pub.price_observed_at, max_age_hours=PRICE_FRESHNESS_HOURS, now=now
            )
            a_fresh = classify_freshness(
                pub.availability_observed_at, max_age_hours=AVAILABILITY_FRESHNESS_HOURS, now=now
            )
            evidenced_weight += DEFAULT_RANKING_WEIGHTS["availability_freshness"]
            requires_confirm = not (p_fresh == "fresh" and a_fresh == "fresh")
            if not requires_confirm:
                weighted_hits += DEFAULT_RANKING_WEIGHTS["availability_freshness"]
                explanations.append(
                    AlternativeExplanation(
                        factor="availability_freshness",
                        status="matched",
                        detail="Recently observed price and availability.",
                    )
                )
            else:
                weighted_hits += DEFAULT_RANKING_WEIGHTS["availability_freshness"] * Decimal("0.30")
                explanations.append(
                    AlternativeExplanation(
                        factor="availability_freshness",
                        status="warning",
                        detail="Price or availability requires confirmation.",
                    )
                )

            rank_score = _qs(min(ONE, weighted_hits))
            # Compatibility score excludes affordability weight so users can compare pure design fit.
            compat_denom = ONE - DEFAULT_RANKING_WEIGHTS["affordability"]
            compat_num = max(Decimal("0"), weighted_hits - DEFAULT_RANKING_WEIGHTS["affordability"] * afford_score)
            compat_score = _qs(min(ONE, compat_num / compat_denom))
            coverage = _qs(min(ONE, evidenced_weight))

            disclaimers: list[str] = [
                "Physical fit in your room is not guaranteed; verify exact dimensions before purchasing."
            ]
            if requires_confirm:
                disclaimers.append("Observed price or availability is stale/unknown; confirm on retailer site.")
            if not impact.is_projection_complete:
                disclaimers.append("Projected room budget is incomplete due to unpriced active items.")

            card = product_cards.get(pid)
            evaluated.append(
                EvaluatedCandidate(
                    product=prod,
                    variant=variant,
                    offer=offer_rec,
                    alternative_kind=alt_kind,
                    image=card.primary_image if card is not None else None,
                    compatibility_score=compat_score,
                    evidence_coverage=coverage,
                    affordability_score=afford_score,
                    style_score=_qs(style_score),
                    material_score=_qs(material_score),
                    rank_score=rank_score,
                    explanations=explanations,
                    budget_impact=impact,
                    requires_dimension_verification=dims_req_verify,
                    requires_price_confirmation=requires_confirm,
                    disclaimers=disclaimers,
                )
            )

        def _sort_key(c: EvaluatedCandidate) -> tuple[Any, ...]:
            price = c.budget_impact.alternative_unit_price
            tie = (str(c.product["id"]), str(c.variant["id"]), str(c.offer.public_offer.id))
            if filters.mode == "lowest_price":
                return (price, -c.compatibility_score, -c.evidence_coverage, *tie)
            if filters.mode == "closest_style":
                return (-c.style_score, -c.evidence_coverage, price, *tie)
            if filters.mode == "similar_material":
                return (-c.material_score, -c.evidence_coverage, price, *tie)
            return (-c.rank_score, -c.evidence_coverage, price, *tie)

        evaluated.sort(key=_sort_key)
        return evaluated


def _to_candidate_response(
    snap: _Snapshot,
    ev: EvaluatedCandidate,
    *,
    rank: int,
) -> BudgetAlternativeCandidate:
    prod = ev.product
    var = ev.variant
    pub = ev.offer.public_offer
    cat_row = snap.active_cats[str(prod["category_id"])]
    brand_row = snap.active_brands.get(str(prod.get("brand_id") or "")) if prod.get("brand_id") else None
    brand = (
        PublicBrandRef(
            id=UUID(str(brand_row["id"])),
            slug=str(brand_row["slug"]),
            name=str(brand_row["name"]),
            country_code=brand_row.get("country_code"),
        )
        if brand_row
        else None
    )
    now = snap.now
    p_fresh = classify_freshness(pub.price_observed_at, max_age_hours=PRICE_FRESHNESS_HOURS, now=now)
    a_fresh = classify_freshness(pub.availability_observed_at, max_age_hours=AVAILABILITY_FRESHNESS_HOURS, now=now)

    return BudgetAlternativeCandidate(
        product_id=UUID(str(prod["id"])),
        product_slug=str(prod["slug"]),
        product_name=str(prod["name"]),
        category=PublicCategoryRef(
            id=UUID(str(cat_row["id"])),
            slug=str(cat_row["slug"]),
            name=str(cat_row["name"]),
        ),
        brand=brand,
        variant_id=UUID(str(var["id"])),
        variant_name=str(var["variant_name"]),
        color_name=var.get("color_name"),
        width_mm=_positive_dim(var.get("width_mm")),
        depth_mm=_positive_dim(var.get("depth_mm")),
        height_mm=_positive_dim(var.get("height_mm")),
        retailer_offer_id=pub.id,
        retailer_name=pub.retailer.name,
        retailer_url_verified=True,
        product_url=pub.product_url,
        image=ev.image,
        alternative_kind=ev.alternative_kind,
        currency=pub.currency,
        unit_price=_q(pub.current_price or ZERO),
        price_observed_at=pub.price_observed_at,
        price_freshness=p_fresh,
        availability_status=pub.availability_status,
        availability_freshness=a_fresh,
        ranking_policy_version=BUDGET_ALTERNATIVE_POLICY_VERSION,
        base_matching_policy_version=BASE_MATCHING_POLICY_VERSION,
        compatibility_score=ev.compatibility_score,
        evidence_coverage=ev.evidence_coverage,
        affordability_score=ev.affordability_score,
        rank_score=ev.rank_score,
        explanations=ev.explanations,
        budget_impact=ev.budget_impact,
        rank=rank,
        requires_dimension_verification=ev.requires_dimension_verification,
        requires_price_confirmation=ev.requires_price_confirmation,
        disclaimers=ev.disclaimers,
    )


class BudgetOptimizationService:
    """Deterministic read-only greedy room-level budget optimization preview engine."""

    @staticmethod
    def build_preview(
        *,
        snap: _Snapshot,
        plan: BudgetPlanResponse,
        allocations: list[BudgetAllocationResponse],
        items: list[BudgetItemResponse],
        category_names: dict[UUID, str],
        room_type: str | None,
        product_cards: dict[str, PublicProductCard],
        req: OptimizationPreviewRequest,
    ) -> OptimizationPreviewResponse:
        baseline = BudgetCalculationService.summarize_items(
            plan=plan,
            allocations=allocations,
            items=items,
            category_names=category_names,
        )
        over_alloc_cats = {
            c.category_id for c in baseline.categories if c.allocated_amount > ZERO and c.projected_expenditure > c.allocated_amount
        }

        locked_skipped = 0
        purchased_skipped = 0
        missing_warnings: list[str] = []
        limitations: list[str] = [
            "Optimization uses a deterministic greedy heuristic and does not guarantee a mathematically global optimum."
        ]

        priced_planned: list[BudgetItemResponse] = []
        for it in items:
            if it.expense_status == "excluded":
                continue
            if it.expense_status == "purchased":
                purchased_skipped += 1
                continue
            if req.preserve_locked and it.is_locked:
                locked_skipped += 1
                continue
            if it.estimated_unit_price is None:
                missing_warnings.append(
                    f"Planned item '{it.item_name}' has no recorded price and was skipped from savings optimization."
                )
                continue
            priced_planned.append(it)

        if baseline.unpriced_item_count > 0:
            missing_warnings.append(
                f"{baseline.unpriced_item_count} active item(s) lack recorded prices; projected totals and savings coverage are incomplete."
            )

        # High expenditure items: items >= 25% of planned priced spend or top 3 descending.
        priced_planned_sorted = sorted(
            priced_planned,
            key=lambda x: (_q((x.estimated_unit_price or ZERO) * Decimal(x.quantity)), str(x.id)),
            reverse=True,
        )
        high_spend_ids = [x.id for x in priced_planned_sorted[:3]]

        # Cap evaluated items cleanly (<= 50).
        optimizable = priced_planned_sorted[: req.max_items]
        if len(priced_planned_sorted) > req.max_items:
            limitations.append(
                f"Evaluated the top {req.max_items} highest-expenditure planned item(s) out of {len(priced_planned_sorted)} eligible."
            )

        # Prioritize items inside over-allocated categories first, then highest line total.
        optimizable.sort(
            key=lambda x: (
                0 if x.category_id in over_alloc_cats else 1,
                -_q((x.estimated_unit_price or ZERO) * Decimal(x.quantity)),
                str(x.id),
            )
        )

        # Maintain a working copy of items so sequential substitutions evaluate against ONE
        # authoritative budget snapshot without overlapping/double-counted savings!
        working_items = list(items)
        working_idx_by_id = {it.id: idx for idx, it in enumerate(working_items)}
        chosen_item_ids: set[UUID] = set()
        substitutions: list[OptimizationSubstitutionProposal] = []
        total_savings = ZERO

        for item in optimizable:
            if item.id in chosen_item_ids:
                continue
            if req.desired_total_savings is not None and total_savings >= req.desired_total_savings:
                break
            cur_summary = BudgetCalculationService.summarize_items(
                plan=plan,
                allocations=allocations,
                items=working_items,
                category_names=category_names,
            )
            if req.target_budget is not None and cur_summary.projected_total_expenditure <= req.target_budget:
                break

            ref = FurnitureCompatibilityService.build_reference_profile(
                snap,
                item=item,
                room_type=room_type,
                preferred_style_slugs=req.preferred_style_slugs,
            )
            raw_cands, _ = FurnitureCompatibilityService.retrieve_eligible_candidates(
                snap,
                ref=ref,
                currency=plan.currency,
                include_same_product_variants=True,
                max_candidates=MAX_CANDIDATES_PER_ITEM,
            )
            ranked = BudgetRecommendationRankingService.evaluate_and_rank(
                snap=snap,
                plan=plan,
                summary=cur_summary,
                item=item,
                ref=ref,
                candidates=raw_cands,
                product_cards=product_cards,
                filters=AlternativeQueryFilters(
                    mode=req.mode,
                    only_lower_price=True,
                    include_same_product_variants=True,
                    preferred_style_slugs=req.preferred_style_slugs,
                    limit=1,
                ),
            )
            if not ranked:
                continue
            best = ranked[0]
            saving = best.budget_impact.potential_savings
            if saving is None or saving <= ZERO:
                continue

            chosen_item_ids.add(item.id)
            total_savings = _q(total_savings + saving)
            pub = best.offer.public_offer
            cur_unit = _q(item.estimated_unit_price or ZERO)
            cur_line = _q(cur_unit * Decimal(item.quantity))

            # Update working snapshot so subsequent items see the adjusted room & category totals.
            idx = working_idx_by_id[item.id]
            working_items[idx] = working_items[idx].model_copy(
                update={
                    "estimated_unit_price": best.budget_impact.alternative_unit_price,
                    "estimated_line_total": best.budget_impact.alternative_line_estimate,
                    "product_id": UUID(str(best.product["id"])),
                    "variant_id": UUID(str(best.variant["id"])),
                    "retailer_offer_id": pub.id,
                    "item_name": str(best.product["name"])[:160],
                }
            )
            reason = (
                f"In over-allocated category; saves {plan.currency} {saving}."
                if item.category_id in over_alloc_cats
                else f"Eligible lower-priced alternative saving {plan.currency} {saving}."
            )
            substitutions.append(
                OptimizationSubstitutionProposal(
                    item_id=item.id,
                    item_name=item.item_name,
                    category_id=item.category_id,
                    category_name=item.category_name,
                    quantity=item.quantity,
                    current_product_id=item.product_id,
                    current_variant_id=item.variant_id,
                    current_unit_price=cur_unit,
                    current_line_estimate=cur_line,
                    proposed_product_id=UUID(str(best.product["id"])),
                    proposed_product_slug=str(best.product["slug"]),
                    proposed_product_name=str(best.product["name"]),
                    proposed_variant_id=UUID(str(best.variant["id"])),
                    proposed_variant_name=str(best.variant["variant_name"]),
                    proposed_offer_id=pub.id,
                    proposed_retailer_name=pub.retailer.name,
                    proposed_unit_price=best.budget_impact.alternative_unit_price,
                    proposed_line_estimate=best.budget_impact.alternative_line_estimate,
                    potential_savings=saving,
                    potential_savings_percentage=best.budget_impact.potential_savings_percentage,
                    alternative_kind=best.alternative_kind,
                    price_freshness=classify_freshness(
                        pub.price_observed_at, max_age_hours=PRICE_FRESHNESS_HOURS, now=snap.now
                    ),
                    availability_status=pub.availability_status,
                    availability_freshness=classify_freshness(
                        pub.availability_observed_at, max_age_hours=AVAILABILITY_FRESHNESS_HOURS, now=snap.now
                    ),
                    compatibility_score=best.compatibility_score,
                    evidence_coverage=best.evidence_coverage,
                    explanations=best.explanations,
                    reason_summary=reason,
                    image=best.image,
                    requires_dimension_verification=best.requires_dimension_verification,
                    requires_price_confirmation=best.requires_price_confirmation,
                )
            )

        proposed_summary = BudgetCalculationService.summarize_items(
            plan=plan,
            allocations=allocations,
            items=working_items,
            category_names=category_names,
        )
        base_by_cat = {c.category_id: c for c in baseline.categories}
        prop_by_cat = {c.category_id: c for c in proposed_summary.categories}
        cat_impacts: list[OptimizationCategoryImpact] = []
        for cid in sorted(set(base_by_cat) | set(prop_by_cat), key=lambda k: base_by_cat[k].category_name if k in base_by_cat else prop_by_cat[k].category_name):
            bc = base_by_cat.get(cid)
            pc = prop_by_cat.get(cid)
            if bc is None or pc is None:
                continue
            cur_over = _q(max(ZERO, bc.projected_expenditure - bc.allocated_amount)) if bc.allocated_amount > ZERO else ZERO
            prop_over = _q(max(ZERO, pc.projected_expenditure - pc.allocated_amount)) if pc.allocated_amount > ZERO else ZERO
            cat_impacts.append(
                OptimizationCategoryImpact(
                    category_id=cid,
                    category_name=bc.category_name,
                    allocated_amount=bc.allocated_amount,
                    current_projected_expenditure=bc.projected_expenditure,
                    proposed_projected_expenditure=pc.projected_expenditure,
                    potential_savings=_q(bc.projected_expenditure - pc.projected_expenditure),
                    current_over_allocation=cur_over,
                    proposed_over_allocation=prop_over,
                    remaining_after_optimization=pc.remaining_allocation,
                )
            )

        if req.target_budget is not None and proposed_summary.projected_total_expenditure > req.target_budget:
            limitations.append(
                f"Target budget ({plan.currency} {req.target_budget}) could not be fully reached "
                "using eligible catalogue alternatives without modifying locked or purchased items."
            )
        if req.desired_total_savings is not None and total_savings < req.desired_total_savings:
            limitations.append(
                f"Desired savings ({plan.currency} {req.desired_total_savings}) could not be fully "
                f"reached; eligible alternatives save {plan.currency} {total_savings}."
            )
        if any(s.requires_dimension_verification for s in substitutions):
            limitations.append("One or more suggested substitutions require physical dimension verification.")

        return OptimizationPreviewResponse(
            budget_plan_id=plan.id,
            session_version=plan.version,
            currency=plan.currency,
            policy_version=BUDGET_OPTIMIZATION_POLICY_VERSION,
            optimizable_item_count=len(optimizable),
            locked_item_skipped_count=locked_skipped,
            purchased_item_skipped_count=purchased_skipped,
            unpriced_item_count=baseline.unpriced_item_count,
            is_projection_complete=baseline.is_projection_complete,
            current_projected_expenditure=baseline.projected_total_expenditure,
            proposed_projected_expenditure=proposed_summary.projected_total_expenditure,
            potential_total_savings=_q(baseline.projected_total_expenditure - proposed_summary.projected_total_expenditure),
            current_remaining_budget=baseline.remaining_budget,
            proposed_remaining_budget=proposed_summary.remaining_budget,
            current_remaining_after_contingency=baseline.remaining_spendable_after_contingency,
            proposed_remaining_after_contingency=proposed_summary.remaining_spendable_after_contingency,
            high_expenditure_items=high_spend_ids,
            over_allocated_categories=sorted(over_alloc_cats, key=str),
            substitutions=substitutions,
            category_impacts=cat_impacts,
            missing_price_warnings=missing_warnings,
            compatibility_limitations=limitations,
            read_only=True,
            paid_ai_triggered=False,
            visual_design_modified=False,
        )


class BudgetAlternativeService:
    """Orchestrates budget alternative discovery, preview, optimization, and atomic apply."""

    def __init__(
        self,
        *,
        budget_service: RoomBudgetService,
        snapshot: _Snapshot,
        product_cards: dict[str, PublicProductCard],
    ) -> None:
        self._budget = budget_service
        self._snap = snapshot
        self._cards = product_cards

    def _get_item(self, items: list[BudgetItemResponse], item_id: UUID) -> BudgetItemResponse:
        match = next((it for it in items if it.id == item_id), None)
        if match is None:
            raise AppError(
                status_code=status.HTTP_404_NOT_FOUND,
                code="BUDGET_ITEM_NOT_FOUND",
                message="Budget item not found in this plan.",
                headers=_headers(),
            )
        return match

    def _resolve_exact_offer_lookup(
        self,
        *,
        product_id: UUID,
        variant_id: UUID,
        retailer_offer_id: UUID,
        currency: SupportedCurrency,
    ) -> tuple[dict[str, Any], dict[str, Any], _EligibleOfferRecord, CatalogueOfferLookup]:
        pid = str(product_id)
        vid = str(variant_id)
        prod = next((p for p in self._snap.products if str(p["id"]) == pid), None)
        if prod is None or ("publication_status" in prod and prod.get("publication_status") != "published"):
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="INELIGIBLE_PRODUCT",
                message="Selected product is missing or no longer published.",
                headers=_headers(),
            )
        cat_str = str(prod.get("category_id") or "")
        if cat_str not in self._snap.active_cats or not is_category_effectively_active(cat_str, self._snap.active_cats):
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="INELIGIBLE_CATEGORY",
                message="Selected product category or ancestor is inactive.",
                headers=_headers(),
            )
        var = next((v for v in self._snap.variants_by_product.get(pid, ()) if str(v["id"]) == vid), None)
        if var is None or ("is_active" in var and not bool(var.get("is_active", False))):
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="INELIGIBLE_VARIANT",
                message="Selected product variant is missing or inactive.",
                headers=_headers(),
            )
        if not FurnitureCompatibilityService.has_approved_media(self._snap, product_id=pid, variant_id=vid):
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="MISSING_APPROVED_MEDIA",
                message="Selected product lacks approved ready catalogue media.",
                headers=_headers(),
            )
        offer_rec = next(
            (r for r in self._snap.offers_by_product.get(pid, ()) if r.public_offer.id == retailer_offer_id),
            None,
        )
        if offer_rec is None:
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="INELIGIBLE_RETAILER_OFFER",
                message="Selected retailer offer is missing, revoked, or unavailable.",
                headers=_headers(),
            )
        if offer_rec.public_offer.currency != currency:
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="CURRENCY_MISMATCH",
                message=(
                    f"Offer currency '{offer_rec.public_offer.currency}' does not match "
                    f"budget currency '{currency}'."
                ),
                headers=_headers(),
            )
        if not FurnitureCompatibilityService.is_eligible_offer(
            self._snap, offer_rec=offer_rec, variant_id=vid, currency=currency
        ):
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="INELIGIBLE_RETAILER_OFFER",
                message="Selected retailer offer failed eligibility, availability, or domain verification.",
                headers=_headers(),
            )
        pub = offer_rec.public_offer
        lookup = CatalogueOfferLookup(
            product_id=product_id,
            variant_id=variant_id,
            offer_id=pub.id,
            category_id=UUID(cat_str),
            item_name=str(prod["name"]),
            unit_price=_q(pub.current_price or ZERO),
            currency=pub.currency,
            observed_at=pub.price_observed_at,
            is_eligible=True,
        )
        return prod, var, offer_rec, lookup

    async def get_item_alternatives(
        self,
        *,
        user_id: UUID,
        budget_id: UUID,
        item_id: UUID,
        filters: AlternativeQueryFilters,
    ) -> BudgetAlternativesResponse:
        plan, allocations, items, cat_names, room = self._budget.get_plan_snapshot_for_user(
            user_id=user_id, budget_id=budget_id
        )
        item = self._get_item(items, item_id)
        summary = BudgetCalculationService.summarize_items(
            plan=plan, allocations=allocations, items=items, category_names=cat_names
        )
        ref = FurnitureCompatibilityService.build_reference_profile(
            self._snap,
            item=item,
            room_type=room.room_type if room else None,
            preferred_style_slugs=filters.preferred_style_slugs,
        )
        raw_cands, total_evaluated = FurnitureCompatibilityService.retrieve_eligible_candidates(
            self._snap,
            ref=ref,
            currency=plan.currency,
            include_same_product_variants=filters.include_same_product_variants,
            max_candidates=MAX_CANDIDATES_PER_ITEM,
        )
        ranked = BudgetRecommendationRankingService.evaluate_and_rank(
            snap=self._snap,
            plan=plan,
            summary=summary,
            item=item,
            ref=ref,
            candidates=raw_cands,
            product_cards=self._cards,
            filters=filters,
        )
        page_slice = ranked[filters.offset : filters.offset + filters.limit]
        out_items = [
            _to_candidate_response(self._snap, ev, rank=filters.offset + idx)
            for idx, ev in enumerate(page_slice, start=1)
        ]
        no_match = None
        if not ranked:
            if filters.mode == "within_category_budget":
                no_match = "No eligible alternatives fit within the remaining category allocation (strict filter not relaxed)."
            elif filters.mode == "within_room_budget":
                no_match = "No eligible alternatives fit within the overall room budget (strict filter not relaxed)."
            else:
                no_match = "No eligible catalogue alternatives match the active category, currency, media, and filter criteria."

        return BudgetAlternativesResponse(
            budget_plan_id=plan.id,
            budget_item_id=item.id,
            session_version=plan.version,
            currency=plan.currency,
            mode=filters.mode,
            total_candidates_evaluated=total_evaluated,
            eligible_alternative_count=len(ranked),
            offset=filters.offset,
            limit=filters.limit,
            has_more=(filters.offset + len(out_items)) < len(ranked),
            is_projection_complete=summary.is_projection_complete,
            current_item=item,
            items=out_items,
            no_match_reason=no_match,
            paid_ai_triggered=False,
            visual_design_modified=False,
        )

    async def preview_alternative(
        self,
        *,
        user_id: UUID,
        budget_id: UUID,
        payload: AlternativePreviewRequest,
    ) -> AlternativePreviewResponse:
        plan, allocations, items, cat_names, room = self._budget.get_plan_snapshot_for_user(
            user_id=user_id, budget_id=budget_id
        )
        item = self._get_item(items, payload.item_id)
        prod, var, offer_rec, _lookup = self._resolve_exact_offer_lookup(
            product_id=payload.product_id,
            variant_id=payload.variant_id,
            retailer_offer_id=payload.retailer_offer_id,
            currency=plan.currency,
        )
        # Ensure category compatibility with current item.
        allowed = collect_active_descendant_ids(str(item.category_id), self._snap.active_cats)
        if str(prod["category_id"]) not in allowed:
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="INCOMPATIBLE_CATEGORY",
                message="Selected alternative belongs to an incompatible furniture category.",
                headers=_headers(),
            )
        summary = BudgetCalculationService.summarize_items(
            plan=plan, allocations=allocations, items=items, category_names=cat_names
        )
        ref = FurnitureCompatibilityService.build_reference_profile(
            self._snap,
            item=item,
            room_type=room.room_type if room else None,
            preferred_style_slugs=payload.preferred_style_slugs,
        )
        alt_kind: AlternativeKind = (
            "alternative_variant"
            if item.product_id is not None and payload.product_id == item.product_id
            else "different_product"
        )
        ranked = BudgetRecommendationRankingService.evaluate_and_rank(
            snap=self._snap,
            plan=plan,
            summary=summary,
            item=item,
            ref=ref,
            candidates=[(prod, var, offer_rec, alt_kind)],
            product_cards=self._cards,
            filters=AlternativeQueryFilters(preferred_style_slugs=payload.preferred_style_slugs),
        )
        if not ranked:
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="INELIGIBLE_RETAILER_OFFER",
                message="Selected alternative could not be evaluated.",
                headers=_headers(),
            )
        candidate = _to_candidate_response(self._snap, ranked[0], rank=1)
        warnings: list[str] = []
        if item.expense_status == "purchased":
            warnings.append("This item is already marked purchased and cannot be automatically replaced.")
        if not candidate.budget_impact.is_projection_complete:
            warnings.append("Projected room budget is incomplete due to unpriced active items.")
        if candidate.requires_price_confirmation:
            warnings.append("Observed price or availability is stale/unknown; confirm on retailer website.")
        return AlternativePreviewResponse(
            budget_plan_id=plan.id,
            budget_item_id=item.id,
            session_version=plan.version,
            currency=plan.currency,
            candidate=candidate,
            warnings=warnings,
            paid_ai_triggered=False,
            visual_design_modified=False,
        )

    async def apply_alternative(
        self,
        *,
        user_id: UUID,
        budget_id: UUID,
        payload: AlternativeApplyRequest,
    ) -> AlternativeApplyResponse:
        plan, _alloc, items, _cat_names, _room = self._budget.get_plan_snapshot_for_user(
            user_id=user_id, budget_id=budget_id
        )
        BudgetValidationService.ensure_active(plan)
        BudgetValidationService.ensure_version(plan, payload.expected_version)
        item = self._get_item(items, payload.item_id)
        prod, _var, _offer_rec, lookup = self._resolve_exact_offer_lookup(
            product_id=payload.product_id,
            variant_id=payload.variant_id,
            retailer_offer_id=payload.retailer_offer_id,
            currency=plan.currency,
        )
        allowed = collect_active_descendant_ids(str(item.category_id), self._snap.active_cats)
        if str(prod["category_id"]) not in allowed:
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="INCOMPATIBLE_CATEGORY",
                message="Selected alternative belongs to an incompatible furniture category.",
                headers=_headers(),
            )
        new_plan, pairs, summary = self._budget.apply_substitutions_atomic(
            user_id=user_id,
            budget_id=budget_id,
            expected_version=payload.expected_version,
            replacements=[(payload.item_id, lookup)],
        )
        prev_item, new_item = pairs[0]
        savings = (
            _q((prev_item.estimated_unit_price - lookup.unit_price) * Decimal(prev_item.quantity))
            if prev_item.estimated_unit_price is not None
            else None
        )
        return AlternativeApplyResponse(
            budget_plan_id=new_plan.id,
            session_version=new_plan.version,
            replaced_item=new_item,
            previous_unit_price=prev_item.estimated_unit_price,
            new_unit_price=lookup.unit_price,
            potential_savings=savings,
            summary=summary,
            paid_ai_triggered=False,
            visual_design_modified=False,
        )

    async def preview_optimization(
        self,
        *,
        user_id: UUID,
        budget_id: UUID,
        payload: OptimizationPreviewRequest,
    ) -> OptimizationPreviewResponse:
        plan, allocations, items, cat_names, room = self._budget.get_plan_snapshot_for_user(
            user_id=user_id, budget_id=budget_id
        )
        return BudgetOptimizationService.build_preview(
            snap=self._snap,
            plan=plan,
            allocations=allocations,
            items=items,
            category_names=cat_names,
            room_type=room.room_type if room else None,
            product_cards=self._cards,
            req=payload,
        )

    async def apply_optimization(
        self,
        *,
        user_id: UUID,
        budget_id: UUID,
        payload: OptimizationApplyRequest,
    ) -> OptimizationApplyResponse:
        plan, _alloc, items, _cat_names, _room = self._budget.get_plan_snapshot_for_user(
            user_id=user_id, budget_id=budget_id
        )
        BudgetValidationService.ensure_active(plan)
        BudgetValidationService.ensure_version(plan, payload.expected_version)

        # Pre-validate EVERY selection before mutating anything (atomic all-or-nothing!).
        items_by_id = {it.id: it for it in items}
        seen_ids: set[UUID] = set()
        replacements: list[tuple[UUID, CatalogueOfferLookup]] = []
        for sel in payload.substitutions:
            if sel.item_id in seen_ids:
                raise AppError(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    code="DUPLICATE_SUBSTITUTION_ITEM",
                    message="Each budget item may appear at most once per optimization apply request.",
                    headers=_headers(),
                )
            seen_ids.add(sel.item_id)
            cur = items_by_id.get(sel.item_id)
            if cur is None:
                raise AppError(
                    status_code=status.HTTP_404_NOT_FOUND,
                    code="BUDGET_ITEM_NOT_FOUND",
                    message="Budget item not found in this plan.",
                    headers=_headers(),
                )
            if cur.is_locked:
                raise AppError(
                    status_code=status.HTTP_409_CONFLICT,
                    code="LOCKED_ITEM_PROTECTED",
                    message=f"Budget item '{cur.item_name}' is locked against optimization.",
                    headers=_headers(),
                )
            prod, _var, _offer_rec, lookup = self._resolve_exact_offer_lookup(
                product_id=sel.product_id,
                variant_id=sel.variant_id,
                retailer_offer_id=sel.retailer_offer_id,
                currency=plan.currency,
            )
            allowed = collect_active_descendant_ids(str(cur.category_id), self._snap.active_cats)
            if str(prod["category_id"]) not in allowed:
                raise AppError(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    code="INCOMPATIBLE_CATEGORY",
                    message="Selected substitution belongs to an incompatible furniture category.",
                    headers=_headers(),
                )
            replacements.append((sel.item_id, lookup))

        new_plan, pairs, summary = self._budget.apply_substitutions_atomic(
            user_id=user_id,
            budget_id=budget_id,
            expected_version=payload.expected_version,
            replacements=replacements,
        )
        total_savings = ZERO
        replaced_items: list[BudgetItemResponse] = []
        applied_ids: list[UUID] = []
        for prev, upd in pairs:
            replaced_items.append(upd)
            applied_ids.append(upd.id)
            if prev.estimated_unit_price is not None and upd.estimated_unit_price is not None:
                total_savings += _q((prev.estimated_unit_price - upd.estimated_unit_price) * Decimal(prev.quantity))

        return OptimizationApplyResponse(
            budget_plan_id=new_plan.id,
            session_version=new_plan.version,
            applied_count=len(applied_ids),
            applied_item_ids=applied_ids,
            replaced_items=replaced_items,
            potential_total_savings=_q(total_savings),
            summary=summary,
            paid_ai_triggered=False,
            visual_design_modified=False,
        )
