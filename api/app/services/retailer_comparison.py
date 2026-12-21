"""Smart Retailer Price Comparison Engine services (PART 14.11).

Service boundaries:
  - `PriceFreshnessService`
  - `ComparableOfferValidator`
  - `RetailerSavingsCalculationService`
  - `RetailerOfferRankingService`
  - `RetailerPriceComparisonService`
  - `ShoppingOfferSelectionService`

Reuses `_Snapshot`, `RetailerUrlValidator`, `ProductPriceSummaryService`,
`classify_freshness`, `RoomBudgetService`, `BudgetCalculationService`, and
`ShoppingListService`. Zero paid AI requests; zero fabricated data.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any
from uuid import UUID

from fastapi import status

from app.core.errors import AppError
from app.schemas.attributes_offers import (
    AVAILABILITY_FRESHNESS_HOURS,
    PRICE_FRESHNESS_HOURS,
    AvailabilityStatus,
    FreshnessState,
    ProductPriceSummaryService,
    classify_freshness,
)
from app.schemas.budget import MONEY_QUANT
from app.schemas.retailer_comparison import (
    BudgetOfferChangeConfirmResponse,
    ComparedRetailerOffer,
    OfferChangeConfirmRequest,
    OfferChangePreviewRequest,
    OfferChangePreviewResponse,
    OfferCommercialTerms,
    OfferPriceHistoryPoint,
    OfferPriceHistoryResponse,
    PricingBasis,
    ProductCondition,
    RetailerComparisonSort,
    ShoppingOfferChangeConfirmResponse,
    VariantPriceComparisonResponse,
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
    is_category_effectively_active,
)
from app.services.retailer_urls import RetailerUrlValidator
from app.services.shopping_lists import ShoppingListCalculationService, ShoppingListService, StoredShoppingListItem

ZERO = Decimal("0.00")
HUNDRED = Decimal("100.00")


def _q(val: Decimal) -> Decimal:
    return val.quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)


def _headers() -> dict[str, str]:
    return {"Cache-Control": "private, no-store"}


@dataclass(frozen=True, slots=True)
class OfferTermsMeta:
    """Optional verified commercial terms for an offer (unknown remains None)."""

    package_quantity: int | None = None
    product_condition: ProductCondition | None = None
    pricing_basis: PricingBasis | None = None
    shipping_charge: Decimal | None = None
    mandatory_additional_charge: Decimal | None = None


@dataclass(frozen=True, slots=True)
class OfferObservationRow:
    observation_id: UUID
    offer_id: UUID
    currency: SupportedCurrency
    observed_price: Decimal | None
    observed_reference_price: Decimal | None
    observed_availability: AvailabilityStatus
    observed_at: datetime


class PriceFreshnessService:
    """Reuses platform 24h price / 12h availability freshness policies."""

    @staticmethod
    def evaluate(
        *,
        price_observed_at: datetime | None,
        availability_observed_at: datetime | None,
        now: datetime | None = None,
    ) -> tuple[FreshnessState, FreshnessState]:
        ref_now = now or datetime.now(UTC)
        p_fresh = classify_freshness(
            price_observed_at, max_age_hours=PRICE_FRESHNESS_HOURS, now=ref_now
        )
        a_fresh = classify_freshness(
            availability_observed_at, max_age_hours=AVAILABILITY_FRESHNESS_HOURS, now=ref_now
        )
        return p_fresh, a_fresh


class ComparableOfferValidator:
    """Enforces exact-variant, verified-domain & compatible commercial-term rules."""

    @staticmethod
    def extract_terms(
        offer_rec: _EligibleOfferRecord,
        extra_meta: OfferTermsMeta | None,
    ) -> OfferCommercialTerms:
        pub = offer_rec.public_offer
        return OfferCommercialTerms(
            package_quantity=extra_meta.package_quantity if extra_meta else None,
            product_condition=extra_meta.product_condition if extra_meta else None,
            pricing_basis=extra_meta.pricing_basis if extra_meta else None,
            tax_included=pub.tax_included,
            delivery_included=pub.delivery_included,
            installation_included=pub.installation_included,
            shipping_charge=_q(extra_meta.shipping_charge) if (extra_meta and extra_meta.shipping_charge is not None) else None,
            mandatory_additional_charge=_q(extra_meta.mandatory_additional_charge) if (extra_meta and extra_meta.mandatory_additional_charge is not None) else None,
        )

    @staticmethod
    def check_offer_eligible(
        snap: _Snapshot,
        *,
        offer_rec: _EligibleOfferRecord,
        variant_id: UUID,
        currency: SupportedCurrency,
    ) -> tuple[bool, str | None]:
        ev = offer_rec.price_eval
        pub = offer_rec.public_offer
        if ev.offer_status != "active":
            return False, None
        if pub.variant_id != variant_id or ev.variant_id != variant_id:
            return False, None
        if pub.currency != currency or ev.currency != currency:
            return False, None
        if pub.current_price is None or pub.current_price < ZERO:
            return False, None
        rid = str(pub.retailer.id)
        ret = snap.active_retailers.get(rid)
        domains = snap.domains_by_retailer.get(rid)
        if not ret or not bool(ret.get("is_active", False)) or not domains:
            return False, None
        try:
            safe_url = RetailerUrlValidator.validate_url(
                pub.product_url,
                retailer_is_active=True,
                domains=domains,
            )
            return True, safe_url
        except ValueError:
            return False, None

    @staticmethod
    def compare_terms(
        *,
        baseline: OfferCommercialTerms | None,
        candidate: OfferCommercialTerms,
    ) -> tuple[bool, list[str], bool]:
        """Returns `(is_comparable, incomparability_reasons, has_unknown_terms)`."""
        reasons: list[str] = []
        unknown = (
            candidate.package_quantity is None
            or candidate.product_condition is None
            or candidate.pricing_basis is None
        )
        if baseline is not None:
            if (
                baseline.package_quantity is not None
                and candidate.package_quantity is not None
                and baseline.package_quantity != candidate.package_quantity
            ):
                reasons.append(
                    f"Package quantity mismatch ({baseline.package_quantity} vs. {candidate.package_quantity})."
                )
            if (
                baseline.product_condition is not None
                and candidate.product_condition is not None
                and baseline.product_condition != candidate.product_condition
            ):
                reasons.append(
                    f"Product condition mismatch ({baseline.product_condition} vs. {candidate.product_condition})."
                )
            if (
                baseline.pricing_basis is not None
                and candidate.pricing_basis is not None
                and baseline.pricing_basis != candidate.pricing_basis
            ):
                reasons.append(
                    f"Pricing basis mismatch ({baseline.pricing_basis} vs. {candidate.pricing_basis})."
                )
        return len(reasons) == 0, reasons, unknown


class RetailerSavingsCalculationService:
    """Authoritative Decimal-only subtotal, delivered-total & savings math."""

    @staticmethod
    def compute_totals(
        *,
        unit_price: Decimal,
        quantity: int,
        terms: OfferCommercialTerms,
    ) -> tuple[Decimal, Decimal | None, Decimal | None, str | None]:
        """Returns `(known_subtotal, known_addl_charges, delivered_total, unavailable_reason)`."""
        sub = _q(_q(unit_price) * Decimal(quantity))

        # Shipping known ONLY if delivery_included is True OR explicit shipping_charge is recorded.
        shipping_known = terms.delivery_included is True or terms.shipping_charge is not None
        shipping_amt = (
            ZERO
            if terms.delivery_included is True
            else (_q(terms.shipping_charge) if terms.shipping_charge is not None else None)
        )
        # Mandatory extra charges known ONLY when explicit numeric value recorded (never treat None as 0).
        mandatory_known = terms.mandatory_additional_charge is not None
        mandatory_amt = (
            _q(terms.mandatory_additional_charge) if terms.mandatory_additional_charge is not None else None
        )

        if not shipping_known or not mandatory_known:
            partial_charges: Decimal | None = None
            if shipping_amt is not None or mandatory_amt is not None:
                partial_charges = _q((shipping_amt or ZERO) + (mandatory_amt or ZERO))
            return (
                sub,
                partial_charges,
                None,
                "Complete delivered total unavailable because shipping or mandatory charges are unknown.",
            )

        addl = _q((shipping_amt or ZERO) + (mandatory_amt or ZERO))
        return sub, addl, _q(sub + addl), None

    @staticmethod
    def compute_savings(
        *,
        baseline_subtotal: Decimal | None,
        baseline_delivered: Decimal | None,
        cand_subtotal: Decimal,
        cand_delivered: Decimal | None,
        is_comparable: bool,
    ) -> tuple[Decimal | None, Decimal | None, str]:
        if not is_comparable or baseline_subtotal is None:
            return None, None, "unavailable"
        # Compare delivered totals strictly when BOTH are known; else compare product subtotals.
        if baseline_delivered is not None and cand_delivered is not None:
            diff = _q(baseline_delivered - cand_delivered)
            pct = _q((diff / baseline_delivered) * HUNDRED) if baseline_delivered > ZERO else None
            return diff, pct, "delivered_total"
        diff = _q(baseline_subtotal - cand_subtotal)
        pct = _q((diff / baseline_subtotal) * HUNDRED) if baseline_subtotal > ZERO else None
        return diff, pct, "product_subtotal"


class RetailerOfferRankingService:
    """Deterministic sorting & Lowest Recorded Price badge gating."""

    @staticmethod
    def rank_and_flag(
        offers: list[ComparedRetailerOffer],
        *,
        sort_by: RetailerComparisonSort,
    ) -> list[ComparedRetailerOffer]:
        fresh_comp_prices = [
            o.recorded_unit_price
            for o in offers
            if o.is_comparable_to_baseline and o.price_freshness == "fresh"
        ]
        lowest_fresh = min(fresh_comp_prices) if fresh_comp_prices else None

        flagged = [
            o.model_copy(
                update={
                    "is_lowest_recorded_price": (
                        lowest_fresh is not None
                        and o.is_comparable_to_baseline
                        and o.price_freshness == "fresh"
                        and o.recorded_unit_price == lowest_fresh
                    )
                }
            )
            for o in offers
        ]

        def _sort_key(o: ComparedRetailerOffer) -> tuple[Any, ...]:
            tie = (o.retailer_name.lower(), str(o.offer_id))
            comp_rank = 0 if o.is_comparable_to_baseline else 1
            if sort_by == "lowest_delivered_total":
                return (
                    comp_rank,
                    0 if o.comparable_delivered_total is not None else 1,
                    o.comparable_delivered_total if o.comparable_delivered_total is not None else Decimal("999999999999"),
                    o.recorded_unit_price,
                    *tie,
                )
            if sort_by == "most_recently_observed":
                ts = -(o.price_observed_at.timestamp()) if o.price_observed_at else float("inf")
                return (comp_rank, ts, o.recorded_unit_price, *tie)
            if sort_by == "fresh_in_stock":
                avail_rank = 0 if (o.availability_status == "in_stock" and o.availability_freshness == "fresh") else 1
                return (comp_rank, avail_rank, o.recorded_unit_price, *tie)
            if sort_by == "retailer_name":
                return (comp_rank, o.retailer_name.lower(), str(o.offer_id))
            # Default: lowest_recorded_price
            return (
                comp_rank,
                o.recorded_unit_price,
                0 if o.price_freshness == "fresh" else 1,
                *tie,
            )

        flagged.sort(key=_sort_key)
        return flagged


class RetailerPriceComparisonService:
    """Public read-only exact-variant retailer comparison & historical observations."""

    def __init__(self, snapshot: _Snapshot) -> None:
        self._snap = snapshot
        self._terms_by_offer: dict[UUID, OfferTermsMeta] = {}
        self._observations_by_offer: dict[UUID, list[OfferObservationRow]] = {}

    def register_offer_terms(self, offer_id: UUID, meta: OfferTermsMeta) -> None:
        self._terms_by_offer[offer_id] = meta

    def register_observations(self, offer_id: UUID, rows: list[OfferObservationRow]) -> None:
        self._observations_by_offer[offer_id] = list(rows)

    def _find_variant(self, slug: str, variant_id: UUID) -> tuple[dict[str, Any], dict[str, Any]]:
        prod = next(
            (p for p in self._snap.products if str(p.get("slug")) == slug),
            None,
        )
        if prod is None or ("publication_status" in prod and prod.get("publication_status") != "published"):
            raise AppError(status_code=status.HTTP_404_NOT_FOUND, code="PRODUCT_NOT_FOUND", message="Published product not found.", headers=_headers())
        cat_s = str(prod.get("category_id") or "")
        if cat_s not in self._snap.active_cats or not is_category_effectively_active(cat_s, self._snap.active_cats):
            raise AppError(status_code=status.HTTP_404_NOT_FOUND, code="PRODUCT_NOT_FOUND", message="Published product not found.", headers=_headers())
        pid = str(prod["id"])
        var = next(
            (v for v in self._snap.variants_by_product.get(pid, ()) if str(v["id"]) == str(variant_id)),
            None,
        )
        if var is None or ("is_active" in var and not bool(var.get("is_active", False))):
            raise AppError(status_code=status.HTTP_404_NOT_FOUND, code="VARIANT_NOT_FOUND", message="Active variant not found for this product.", headers=_headers())
        return prod, var

    async def compare_variant_offers(
        self,
        *,
        slug: str,
        variant_id: UUID,
        currency: SupportedCurrency = "INR",
        requested_quantity: int = 1,
        baseline_offer_id: UUID | None = None,
        sort_by: RetailerComparisonSort = "lowest_recorded_price",
        limit: int = 25,
    ) -> VariantPriceComparisonResponse:
        prod, var = self._find_variant(slug, variant_id)
        pid = UUID(str(prod["id"]))
        cap = max(1, min(limit, 50))
        recs = list(self._snap.offers_by_product.get(str(pid), ()))[:100]

        eligible: list[tuple[_EligibleOfferRecord, str, OfferCommercialTerms]] = []
        for rec in recs:
            ok, safe_url = ComparableOfferValidator.check_offer_eligible(
                self._snap, offer_rec=rec, variant_id=variant_id, currency=currency
            )
            if ok and safe_url is not None:
                terms = ComparableOfferValidator.extract_terms(
                    rec, self._terms_by_offer.get(rec.public_offer.id)
                )
                eligible.append((rec, safe_url, terms))

        # Reuse ProductPriceSummaryService for single-currency sanity summary.
        _ = ProductPriceSummaryService.summarize([r[0].price_eval for r in eligible], now=self._snap.now)

        # Baseline offer: explicit baseline_offer_id if eligible, else first eligible offer with terms.
        base_entry = (
            next((e for e in eligible if e[0].public_offer.id == baseline_offer_id), None)
            if baseline_offer_id is not None
            else (eligible[0] if eligible else None)
        )
        base_terms = base_entry[2] if base_entry else None
        base_sub: Decimal | None = None
        base_del: Decimal | None = None
        if base_entry is not None and base_entry[0].public_offer.current_price is not None:
            base_sub, _ba, base_del, _br = RetailerSavingsCalculationService.compute_totals(
                unit_price=base_entry[0].public_offer.current_price,
                quantity=requested_quantity,
                terms=base_entry[2],
            )

        compared: list[ComparedRetailerOffer] = []
        incomp_count = 0
        for rec, safe_url, terms in eligible:
            pub = rec.public_offer
            unit_p = _q(pub.current_price or ZERO)
            p_fresh, a_fresh = PriceFreshnessService.evaluate(
                price_observed_at=pub.price_observed_at,
                availability_observed_at=pub.availability_observed_at,
                now=self._snap.now,
            )
            is_comp, incomp_reasons, has_unk = ComparableOfferValidator.compare_terms(
                baseline=base_terms, candidate=terms
            )
            if not is_comp:
                incomp_count += 1
            sub, addl, del_total, del_reason = RetailerSavingsCalculationService.compute_totals(
                unit_price=unit_p, quantity=requested_quantity, terms=terms
            )
            sav, sav_pct, sav_basis = RetailerSavingsCalculationService.compute_savings(
                baseline_subtotal=base_sub,
                baseline_delivered=base_del,
                cand_subtotal=sub,
                cand_delivered=del_total,
                is_comparable=is_comp,
            )
            warnings: list[str] = []
            if p_fresh != "fresh":
                warnings.append("Recorded price is stale/unknown; confirm on retailer website.")
            if a_fresh != "fresh":
                warnings.append("Availability is stale/unknown; not confirmed stock.")
            if has_unk:
                warnings.append("One or more commercial terms (package qty, condition, or pricing basis) are unknown.")
            if del_reason:
                warnings.append(del_reason)
            if not is_comp:
                warnings.extend(incomp_reasons)

            compared.append(
                ComparedRetailerOffer(
                    offer_id=pub.id,
                    product_id=pid,
                    variant_id=variant_id,
                    retailer_id=pub.retailer.id,
                    retailer_name=pub.retailer.name,
                    retailer_logo_url=pub.retailer.logo_url,
                    product_url=safe_url,
                    retailer_url_verified=True,
                    currency=currency,
                    recorded_unit_price=unit_p,
                    reference_price=_q(pub.reference_price) if pub.reference_price is not None else None,
                    requested_quantity=requested_quantity,
                    known_offer_subtotal=sub,
                    known_additional_charges=addl,
                    comparable_delivered_total=del_total,
                    delivered_total_unavailable_reason=del_reason,
                    availability_status=pub.availability_status,
                    price_freshness=p_fresh,
                    availability_freshness=a_fresh,
                    price_observed_at=pub.price_observed_at,
                    availability_observed_at=pub.availability_observed_at,
                    commercial_terms=terms,
                    is_comparable_to_baseline=is_comp,
                    incomparability_reasons=incomp_reasons,
                    has_unknown_commercial_terms=has_unk,
                    potential_savings_vs_baseline=sav,
                    potential_savings_percentage=sav_pct,
                    savings_basis=sav_basis,  # type: ignore[arg-type]
                    warnings=warnings,
                )
            )

        ranked = RetailerOfferRankingService.rank_and_flag(compared, sort_by=sort_by)[:cap]
        fresh_prices = [o.recorded_unit_price for o in ranked if o.is_comparable_to_baseline and o.price_freshness == "fresh"]
        del_totals = [o.comparable_delivered_total for o in ranked if o.is_comparable_to_baseline and o.comparable_delivered_total is not None]

        return VariantPriceComparisonResponse(
            product_id=pid,
            product_slug=slug,
            product_name=str(prod["name"]),
            variant_id=variant_id,
            variant_name=str(var["variant_name"]),
            currency=currency,
            requested_quantity=requested_quantity,
            sort_by=sort_by,
            baseline_offer_id=base_entry[0].public_offer.id if base_entry else None,
            eligible_offer_count=len(eligible),
            comparable_offer_count=len(eligible) - incomp_count,
            lowest_fresh_recorded_price=min(fresh_prices) if fresh_prices else None,
            lowest_known_delivered_total=min(del_totals) if del_totals else None,
            offers=ranked,
            excluded_incomparable_count=incomp_count,
            paid_ai_triggered=False,
        )

    async def get_offer_price_history(
        self, *, offer_id: UUID, limit: int = 90
    ) -> OfferPriceHistoryResponse:
        # Locate offer cleanly in eligible snapshot only (never leak unpublished/internal offers).
        found_rec: _EligibleOfferRecord | None = None
        for prod in self._snap.products:
            if "publication_status" in prod and prod.get("publication_status") != "published":
                continue
            pid = str(prod["id"])
            for r in self._snap.offers_by_product.get(pid, ()):
                if r.public_offer.id == offer_id:
                    found_rec = r
                    break
            if found_rec is not None:
                break
        if found_rec is None:
            raise AppError(status_code=status.HTTP_404_NOT_FOUND, code="OFFER_NOT_FOUND", message="Eligible retailer offer not found.", headers=_headers())
        ok, _url = ComparableOfferValidator.check_offer_eligible(
            self._snap,
            offer_rec=found_rec,
            variant_id=found_rec.public_offer.variant_id,
            currency=found_rec.public_offer.currency,
        )
        if not ok:
            raise AppError(status_code=status.HTTP_404_NOT_FOUND, code="OFFER_NOT_FOUND", message="Eligible retailer offer not found.", headers=_headers())

        pub = found_rec.public_offer
        raw_obs = [
            o for o in self._observations_by_offer.get(offer_id, ())
            if o.currency == pub.currency
        ]
        raw_obs.sort(key=lambda o: o.observed_at)
        raw_obs = raw_obs[-max(1, min(limit, 365)) :]
        points = [
            OfferPriceHistoryPoint(
                observation_id=o.observation_id,
                observed_at=o.observed_at,
                recorded_price=_q(o.observed_price) if o.observed_price is not None else None,
                observed_reference_price=_q(o.observed_reference_price) if o.observed_reference_price is not None else None,
                currency=o.currency,
                availability_status=o.observed_availability,
            )
            for o in raw_obs
        ]
        prices = [p.recorded_price for p in points if p.recorded_price is not None]
        sufficient = len(prices) >= 2
        return OfferPriceHistoryResponse(
            offer_id=offer_id,
            retailer_name=pub.retailer.name,
            currency=pub.currency,
            current_recorded_price=_q(pub.current_price) if pub.current_price is not None else None,
            historical_lowest_recorded_price=min(prices) if prices else None,
            historical_highest_recorded_price=max(prices) if prices else None,
            observation_count=len(points),
            has_sufficient_history=sufficient,
            unavailable_reason=(
                None if sufficient else "Insufficient verified historical observations recorded for a price trend."
            ),
            points=points,
            paid_ai_triggered=False,
        )


class ShoppingOfferSelectionService:
    """Two-step confirmed retailer offer switching preserving variant & purchase history."""

    def __init__(
        self,
        *,
        comparison: RetailerPriceComparisonService,
        budget_service: RoomBudgetService,
        shopping_service: ShoppingListService,
    ) -> None:
        self._comp = comparison
        self._budget = budget_service
        self._shopping = shopping_service

    def _resolve_exact_same_variant(
        self,
        *,
        product_id: UUID,
        variant_id: UUID,
        new_offer_id: UUID,
        current_offer_id: UUID | None,
        currency: SupportedCurrency,
    ) -> tuple[_EligibleOfferRecord, bool, list[str]]:
        recs = self._comp._snap.offers_by_product.get(str(product_id), ())
        target = next((r for r in recs if r.public_offer.id == new_offer_id), None)
        if target is None:
            raise AppError(status_code=status.HTTP_400_BAD_REQUEST, code="INELIGIBLE_RETAILER_OFFER", message="Alternative offer is missing or no longer eligible.", headers=_headers())
        if target.public_offer.currency != currency:
            raise AppError(status_code=status.HTTP_400_BAD_REQUEST, code="CURRENCY_MISMATCH", message="Alternative offer currency does not match.", headers=_headers())
        if target.public_offer.variant_id != variant_id:
            raise AppError(status_code=status.HTTP_400_BAD_REQUEST, code="VARIANT_MISMATCH", message="Retailer offer switching must preserve the exact same product variant.", headers=_headers())
        ok, _url = ComparableOfferValidator.check_offer_eligible(
            self._comp._snap, offer_rec=target, variant_id=variant_id, currency=currency
        )
        if not ok:
            raise AppError(status_code=status.HTTP_400_BAD_REQUEST, code="INELIGIBLE_RETAILER_OFFER", message="Alternative offer failed eligibility or domain verification.", headers=_headers())
        base_terms = (
            ComparableOfferValidator.extract_terms(
                next(r for r in recs if r.public_offer.id == current_offer_id),
                self._comp._terms_by_offer.get(current_offer_id),
            )
            if current_offer_id and any(r.public_offer.id == current_offer_id for r in recs)
            else None
        )
        cand_terms = ComparableOfferValidator.extract_terms(
            target, self._comp._terms_by_offer.get(new_offer_id)
        )
        is_comp, reasons, has_unk = ComparableOfferValidator.compare_terms(
            baseline=base_terms, candidate=cand_terms
        )
        warnings = list(reasons)
        if has_unk:
            warnings.append("One or more commercial terms on the alternative offer are unknown.")
        return target, is_comp, warnings

    async def preview_shopping_list_offer_change(
        self,
        *,
        user_id: UUID,
        list_id: UUID,
        item_id: UUID,
        payload: OfferChangePreviewRequest,
    ) -> OfferChangePreviewResponse:
        async with self._shopping._store.lock:
            sl = self._shopping._get_list_owned(user_id, list_id)
            item = self._shopping._store.items.get(item_id)
            if item is None or item.shopping_list_id != list_id:
                raise AppError(status_code=status.HTTP_404_NOT_FOUND, code="SHOPPING_LIST_ITEM_NOT_FOUND", message="Shopping list item not found.", headers=_headers())
            if item.product_id is None or item.variant_id is None:
                raise AppError(status_code=status.HTTP_400_BAD_REQUEST, code="VARIANT_REQUIRED", message="Retailer offer switching requires a catalogue-linked variant.", headers=_headers())
            recs = self._shopping.purchases.list_for_item(item.id)
            p_qty, rem_qty, _ps, _el, est_rem, _conf, _unk = ShoppingListCalculationService.derive_item_metrics(item=item, purchase_records=recs)
            target, is_comp, warnings = self._resolve_exact_same_variant(
                product_id=item.product_id,
                variant_id=item.variant_id,
                new_offer_id=payload.new_retailer_offer_id,
                current_offer_id=item.retailer_offer_id,
                currency=sl.currency,
            )
            pub = target.public_offer
            new_unit = _q(pub.current_price or ZERO)
            prop_rem_sub = _q(new_unit * Decimal(rem_qty))
            cur_rem_sub = est_rem if rem_qty > 0 else ZERO
            savings = _q(cur_rem_sub - prop_rem_sub) if (is_comp and cur_rem_sub is not None) else None
            savings_pct = _q((savings / cur_rem_sub) * HUNDRED) if (savings is not None and cur_rem_sub and cur_rem_sub > ZERO) else None
            if p_qty > 0:
                warnings.append(f"{p_qty} already-purchased unit(s) keep their historical purchase records unchanged.")
            return OfferChangePreviewResponse(
                target_kind="shopping_list_item",
                target_container_id=sl.id,
                target_item_id=item.id,
                session_version=sl.version,
                product_id=item.product_id,
                variant_id=item.variant_id,
                currency=sl.currency,
                remaining_quantity=rem_qty,
                current_offer_id=item.retailer_offer_id,
                current_unit_price=item.estimated_unit_price,
                current_remaining_subtotal=cur_rem_sub,
                proposed_offer_id=pub.id,
                proposed_retailer_name=pub.retailer.name,
                proposed_unit_price=new_unit,
                proposed_remaining_subtotal=prop_rem_sub,
                potential_savings=savings,
                potential_savings_percentage=savings_pct,
                is_comparable=is_comp,
                warnings=warnings,
                paid_ai_triggered=False,
                visual_design_modified=False,
            )

    async def confirm_shopping_list_offer_change(
        self,
        *,
        user_id: UUID,
        list_id: UUID,
        item_id: UUID,
        payload: OfferChangeConfirmRequest,
    ) -> ShoppingOfferChangeConfirmResponse:
        async with self._shopping._store.lock:
            sl = self._shopping._get_list_owned(user_id, list_id)
            self._shopping._ensure_active(sl)
            self._shopping._ensure_version(sl, payload.expected_version)
            item = self._shopping._store.items.get(item_id)
            if item is None or item.shopping_list_id != list_id:
                raise AppError(status_code=status.HTTP_404_NOT_FOUND, code="SHOPPING_LIST_ITEM_NOT_FOUND", message="Shopping list item not found.", headers=_headers())
            if item.product_id is None or item.variant_id is None:
                raise AppError(status_code=status.HTTP_400_BAD_REQUEST, code="VARIANT_REQUIRED", message="Item must reference a catalogue variant.", headers=_headers())
            recs = self._shopping.purchases.list_for_item(item.id)
            _pq, rem_qty, _ps, _el, est_rem, _conf, _unk = ShoppingListCalculationService.derive_item_metrics(item=item, purchase_records=recs)
            target, _is_comp, _warn = self._resolve_exact_same_variant(
                product_id=item.product_id,
                variant_id=item.variant_id,
                new_offer_id=payload.new_retailer_offer_id,
                current_offer_id=item.retailer_offer_id,
                currency=sl.currency,
            )
            pub = target.public_offer
            new_unit = _q(pub.current_price or ZERO)
            now = datetime.now(UTC)
            upd = StoredShoppingListItem(
                id=item.id, shopping_list_id=item.shopping_list_id,
                product_id=item.product_id, variant_id=item.variant_id,
                retailer_offer_id=pub.id, budget_item_id=item.budget_item_id,
                recognized_object_id=item.recognized_object_id,
                source_design_revision_id=item.source_design_revision_id,
                category_id=item.category_id, item_name=item.item_name,
                quantity=item.quantity, estimated_unit_price=new_unit,
                price_observed_at=pub.price_observed_at, priority=item.priority,
                is_excluded=item.is_excluded, notes=item.notes,
                created_at=item.created_at, updated_at=now,
            )
            self._shopping._store.items[item.id] = upd
            new_sl = type(sl)(
                id=sl.id, user_id=sl.user_id, room_id=sl.room_id,
                design_revision_id=sl.design_revision_id, budget_plan_id=sl.budget_plan_id,
                name=sl.name, description=sl.description, currency=sl.currency,
                status=sl.status, version=sl.version + 1,
                created_at=sl.created_at, updated_at=now, archived_at=sl.archived_at,
            )
            self._shopping._store.lists[list_id] = new_sl
            savings = _q(est_rem - _q(new_unit * Decimal(rem_qty))) if (est_rem is not None and rem_qty > 0) else None
            return ShoppingOfferChangeConfirmResponse(
                shopping_list_id=new_sl.id,
                session_version=new_sl.version,
                updated_item=self._shopping.items_svc.resolve_item(new_sl, upd),
                potential_savings=savings,
                paid_ai_triggered=False,
                visual_design_modified=False,
            )

    async def preview_budget_offer_change(
        self,
        *,
        user_id: UUID,
        budget_id: UUID,
        item_id: UUID,
        payload: OfferChangePreviewRequest,
    ) -> OfferChangePreviewResponse:
        plan, allocs, items, cats, _rm = self._budget.get_plan_snapshot_for_user(
            user_id=user_id, budget_id=budget_id
        )
        item = next((i for i in items if i.id == item_id), None)
        if item is None:
            raise AppError(status_code=status.HTTP_404_NOT_FOUND, code="BUDGET_ITEM_NOT_FOUND", message="Budget item not found.", headers=_headers())
        if item.product_id is None or item.variant_id is None:
            raise AppError(status_code=status.HTTP_400_BAD_REQUEST, code="VARIANT_REQUIRED", message="Budget item must reference a catalogue variant.", headers=_headers())
        if item.expense_status == "purchased":
            raise AppError(status_code=status.HTTP_400_BAD_REQUEST, code="PURCHASED_ITEM_PROTECTED", message="Fully purchased budget items cannot switch retailer offers.", headers=_headers())
        target, is_comp, warnings = self._resolve_exact_same_variant(
            product_id=item.product_id,
            variant_id=item.variant_id,
            new_offer_id=payload.new_retailer_offer_id,
            current_offer_id=item.retailer_offer_id,
            currency=plan.currency,
        )
        pub = target.public_offer
        new_unit = _q(pub.current_price or ZERO)
        rem_qty = max(0, item.quantity - item.purchased_quantity)
        cur_rem = _q(item.estimated_unit_price * Decimal(rem_qty)) if item.estimated_unit_price is not None else None
        prop_rem = _q(new_unit * Decimal(rem_qty))
        summary = BudgetCalculationService.summarize_items(plan=plan, allocations=allocs, items=items, category_names=cats)
        proj_after = _q(summary.projected_total_expenditure - (cur_rem or ZERO) + prop_rem)
        rem_after = _q(plan.total_budget - proj_after)
        cat_s = next((c for c in summary.categories if c.category_id == item.category_id), None)
        cat_after = _q((cat_s.projected_expenditure if cat_s else ZERO) - (cur_rem or ZERO) + prop_rem)
        savings = _q(cur_rem - prop_rem) if (is_comp and cur_rem is not None) else None
        savings_pct = _q((savings / cur_rem) * HUNDRED) if (savings is not None and cur_rem and cur_rem > ZERO) else None
        return OfferChangePreviewResponse(
            target_kind="budget_item",
            target_container_id=plan.id,
            target_item_id=item.id,
            session_version=plan.version,
            product_id=item.product_id,
            variant_id=item.variant_id,
            currency=plan.currency,
            remaining_quantity=rem_qty,
            current_offer_id=item.retailer_offer_id,
            current_unit_price=item.estimated_unit_price,
            current_remaining_subtotal=cur_rem,
            proposed_offer_id=pub.id,
            proposed_retailer_name=pub.retailer.name,
            proposed_unit_price=new_unit,
            proposed_remaining_subtotal=prop_rem,
            potential_savings=savings,
            potential_savings_percentage=savings_pct,
            projected_budget_before=summary.projected_total_expenditure,
            projected_budget_after=proj_after,
            projected_remaining_budget_after=rem_after,
            projected_category_after=cat_after,
            is_comparable=is_comp,
            warnings=warnings,
            paid_ai_triggered=False,
            visual_design_modified=False,
        )

    async def confirm_budget_offer_change(
        self,
        *,
        user_id: UUID,
        budget_id: UUID,
        item_id: UUID,
        payload: OfferChangeConfirmRequest,
    ) -> BudgetOfferChangeConfirmResponse:
        plan, _alloc, items, _cats, _rm = self._budget.get_plan_snapshot_for_user(
            user_id=user_id, budget_id=budget_id
        )
        BudgetValidationService.ensure_active(plan)
        BudgetValidationService.ensure_version(plan, payload.expected_version)
        item = next((i for i in items if i.id == item_id), None)
        if item is None:
            raise AppError(status_code=status.HTTP_404_NOT_FOUND, code="BUDGET_ITEM_NOT_FOUND", message="Budget item not found.", headers=_headers())
        if item.product_id is None or item.variant_id is None:
            raise AppError(status_code=status.HTTP_400_BAD_REQUEST, code="VARIANT_REQUIRED", message="Budget item must reference a catalogue variant.", headers=_headers())
        target, is_comp, _warn = self._resolve_exact_same_variant(
            product_id=item.product_id,
            variant_id=item.variant_id,
            new_offer_id=payload.new_retailer_offer_id,
            current_offer_id=item.retailer_offer_id,
            currency=plan.currency,
        )
        pub = target.public_offer
        new_unit = _q(pub.current_price or ZERO)
        rem_qty = max(0, item.quantity - item.purchased_quantity)
        cur_rem = _q(item.estimated_unit_price * Decimal(rem_qty)) if item.estimated_unit_price is not None else None
        lookup = CatalogueOfferLookup(
            product_id=item.product_id,
            variant_id=item.variant_id,
            offer_id=pub.id,
            category_id=item.category_id,
            item_name=item.item_name,
            unit_price=new_unit,
            currency=plan.currency,
            observed_at=pub.price_observed_at,
            is_eligible=True,
        )
        new_plan, pairs, summary = self._budget.apply_substitutions_atomic(
            user_id=user_id,
            budget_id=budget_id,
            expected_version=payload.expected_version,
            replacements=[(item_id, lookup)],
        )
        savings = _q(cur_rem - _q(new_unit * Decimal(rem_qty))) if (is_comp and cur_rem is not None) else None
        return BudgetOfferChangeConfirmResponse(
            budget_plan_id=new_plan.id,
            session_version=new_plan.version,
            updated_item=pairs[0][1],
            summary=summary,
            potential_savings=savings,
            paid_ai_triggered=False,
            visual_design_modified=False,
        )
