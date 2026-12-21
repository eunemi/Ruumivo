"""Modular AI Furniture Recognition, Normalization, Candidate Retrieval, Matching & Ranking (PART 13.12).

Service boundaries:
  - `FurnitureObjectNormalizer`
  - `FurnitureRecognitionService`
  - `CatalogueCandidateService`
  - `FurnitureMatchingService`
  - `FurnitureMatchRankingService`
  - `FurnitureRecognitionOrchestrator`
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Protocol
from uuid import UUID

from app.ai.furniture_recognition.contracts import (
    RANKING_POLICY_VERSION,
    RECOGNITION_POLICY_VERSION,
    RECOGNITION_SCHEMA_VERSION,
    DetectedFurnitureObject,
    FurnitureRecognitionResult,
    MatchClassification,
    MatchExplanation,
    NormalizedBoundingBox,
    RankedFurnitureMatch,
)
from app.schemas.attributes_offers import SupportedCurrency
from app.schemas.public_catalogue import PublicProductCard
from app.services.public_catalogue import (
    _Snapshot,
    collect_active_descendant_ids,
    format_attribute_value,
)

# Proposed initial engineering weights (sum = 1.00; NOT empirically calibrated yet).
RANKING_WEIGHTS: dict[str, Decimal] = {
    "color": Decimal("0.20"),
    "material_finish": Decimal("0.20"),
    "shape": Decimal("0.20"),
    "style": Decimal("0.15"),
    "budget": Decimal("0.15"),
    "availability": Decimal("0.10"),
}

_LABEL_TO_CATEGORY_SLUG: dict[str, str] = {
    "sofa": "sofas",
    "couch": "sofas",
    "armchair": "chairs",
    "chair": "chairs",
    "dining chair": "chairs",
    "office chair": "office-furniture",
    "bed": "beds-and-bedroom-furniture",
    "coffee table": "tables",
    "dining table": "kitchen-and-dining-furniture",
    "side table": "tables",
    "desk": "office-furniture",
    "tv unit": "storage-and-cabinets",
    "cabinet": "storage-and-cabinets",
    "bookshelf": "storage-and-cabinets",
    "wardrobe": "storage-and-cabinets",
    "floor lamp": "lighting",
    "pendant light": "lighting",
    "rug": "rugs-and-textiles",
    "curtain": "rugs-and-textiles",
    "decorative mirror": "home-decor",
    "planter": "home-decor",
    "wall decor": "home-decor",
}


class VisionObjectDetector(Protocol):
    """Approved vision adapter protocol (never invokes unapproved providers)."""

    def detect_furniture(
        self,
        *,
        design_id: UUID,
        image_bytes: bytes,
        content_type: str,
        source_image_identity: str,
    ) -> dict[str, Any]: ...


class FurnitureObjectNormalizer:
    """Validates and normalizes untrusted AI vision output into strict public-safe objects."""

    @staticmethod
    def normalize_objects(
        raw_objects: list[dict[str, Any]],
        *,
        active_categories_by_slug: dict[str, dict[str, Any]],
        max_objects: int = 25,
    ) -> tuple[list[DetectedFurnitureObject], list[str]]:
        limitations: list[str] = []
        normalized: list[DetectedFurnitureObject] = []

        for idx, raw in enumerate(raw_objects[:max_objects]):
            if not isinstance(raw, dict):
                continue
            label = str(raw.get("object_label") or "").strip()[:120]
            if not label:
                continue

            # Map to actual approved active category; preserve unknown as category_id=None.
            raw_cat_slug = str(raw.get("category_slug") or _LABEL_TO_CATEGORY_SLUG.get(label.lower(), "")).strip().lower()
            cat_row = active_categories_by_slug.get(raw_cat_slug)
            cat_id = UUID(str(cat_row["id"])) if cat_row else None
            uncertainty = [str(u)[:200] for u in (raw.get("uncertainty_notes") or []) if str(u).strip()][:8]
            if cat_id is None:
                uncertainty.append(f"No approved catalogue category matched label '{label}'.")

            # Strict bounding box validation (optional; NEVER fabricate coordinates).
            bbox: NormalizedBoundingBox | None = None
            raw_box = raw.get("bounding_box")
            if isinstance(raw_box, dict):
                try:
                    bbox = NormalizedBoundingBox(
                        x=float(raw_box["x"]),
                        y=float(raw_box["y"]),
                        width=float(raw_box["width"]),
                        height=float(raw_box["height"]),
                    )
                except Exception:
                    bbox = None
                    uncertainty.append("Provider bounding box failed boundary validation and was omitted.")

            vis = str(raw.get("visibility_status") or "visible").lower()
            if vis not in ("visible", "partial", "uncertain"):
                vis = "uncertain"
            occ = str(raw.get("occlusion_status") or "unknown").lower()
            if occ not in ("none", "partial", "heavy", "unknown"):
                occ = "unknown"
            rel_size = str(raw.get("relative_size") or "unknown").lower()
            if rel_size not in ("compact", "medium", "large", "unknown"):
                rel_size = "unknown"

            # Never preserve fabricated SKU/manufacturer model claims from image guesses.
            normalized.append(
                DetectedFurnitureObject(
                    object_id=str(raw.get("object_id") or f"obj-{idx + 1}")[:64],
                    object_label=label,
                    category_id=cat_id,
                    category_candidates=[raw_cat_slug] if raw_cat_slug else [],
                    object_description=str(raw.get("object_description") or "").strip()[:500] or None,
                    dominant_colors=[str(c).strip().lower()[:40] for c in (raw.get("dominant_colors") or []) if str(c).strip()][:6],
                    material_candidates=[str(m).strip().lower()[:60] for m in (raw.get("material_candidates") or []) if str(m).strip()][:6],
                    finish_candidates=[str(f).strip().lower()[:60] for f in (raw.get("finish_candidates") or []) if str(f).strip()][:6],
                    shape=str(raw.get("shape") or "").strip().lower()[:60] or None,
                    design_style_candidates=[str(s).strip().lower()[:60] for s in (raw.get("design_style_candidates") or []) if str(s).strip()][:6],
                    relative_size=rel_size,  # type: ignore[arg-type]
                    bounding_box=bbox,
                    visibility_status=vis,  # type: ignore[arg-type]
                    occlusion_status=occ,  # type: ignore[arg-type]
                    uncertainty_notes=uncertainty,
                )
            )

        if len(raw_objects) > max_objects:
            limitations.append(f"Detected object list truncated to configured limit ({max_objects}).")
        limitations.append("Physical furniture dimensions cannot be reliably inferred from a single room image.")
        return normalized, limitations


class FurnitureRecognitionService:
    """Runs structured furniture recognition solely through an explicitly approved detector."""

    def __init__(self, *, detector: VisionObjectDetector | None, provider: str, model: str, max_objects: int = 25) -> None:
        self._detector = detector
        self._provider = provider
        self._model = model
        self._max_objects = max_objects

    def recognize(
        self,
        *,
        design_id: UUID,
        image_bytes: bytes,
        content_type: str,
        source_image_identity: str,
        active_categories_by_slug: dict[str, dict[str, Any]],
    ) -> FurnitureRecognitionResult:
        if self._detector is None:
            raise RuntimeError("No approved vision detector configured for furniture recognition.")
        raw = self._detector.detect_furniture(
            design_id=design_id,
            image_bytes=image_bytes,
            content_type=content_type,
            source_image_identity=source_image_identity,
        )
        raw_objs = raw.get("detected_objects") if isinstance(raw, dict) else []
        if not isinstance(raw_objs, list):
            raise ValueError("Vision provider returned invalid detected_objects payload.")
        objs, limitations = FurnitureObjectNormalizer.normalize_objects(
            raw_objs,
            active_categories_by_slug=active_categories_by_slug,
            max_objects=self._max_objects,
        )
        return FurnitureRecognitionResult(
            schema_version=RECOGNITION_SCHEMA_VERSION,
            generated_design_id=design_id,
            source_image_identity=source_image_identity,
            provider=self._provider,
            model=self._model,
            recognition_status="completed" if objs else "partial",
            detected_objects=objs,
            analysis_limitations=limitations,
            created_at=datetime.now(timezone.utc),
        )


@dataclass(frozen=True, slots=True)
class CandidateVariantBundle:
    product: dict[str, Any]
    variant: dict[str, Any]
    best_offer_id: UUID | None
    best_price: Decimal | None
    offer_fresh: bool
    availability_status: str
    product_card: PublicProductCard


class CatalogueCandidateService:
    """Retrieves strictly eligible, bounded catalogue candidates matching object category."""

    @staticmethod
    def retrieve_candidates(
        snap: _Snapshot,
        detected_obj: DetectedFurnitureObject,
        *,
        currency: SupportedCurrency = "INR",
        max_candidates: int = 50,
    ) -> list[tuple[dict[str, Any], dict[str, Any]]]:
        # Hard category eligibility gate: unknown category yields zero forced matches.
        if detected_obj.category_id is None:
            return []
        cat_id_str = str(detected_obj.category_id)
        if cat_id_str not in snap.active_cats:
            return []
        allowed_cats = collect_active_descendant_ids(cat_id_str, snap.active_cats)

        out: list[tuple[dict[str, Any], dict[str, Any]]] = []
        for prod in snap.products:
            if str(prod["category_id"]) not in allowed_cats:
                continue
            pid = str(prod["id"])
            for variant in snap.variants_by_product.get(pid, ()):
                out.append((prod, variant))
                if len(out) >= max_candidates:
                    return out
        return out


class FurnitureMatchingService:
    """Scores a single `(object, product, variant, offer)` tuple with separate evidence coverage."""

    @staticmethod
    def score_candidate(
        snap: _Snapshot,
        detected_obj: DetectedFurnitureObject,
        prod: dict[str, Any],
        variant: dict[str, Any],
        *,
        currency: SupportedCurrency = "INR",
        max_budget: Decimal | None = None,
        preferred_style_slugs: list[str] | None = None,
    ) -> tuple[Decimal, Decimal, MatchClassification, list[MatchExplanation], UUID | None]:
        pid = str(prod["id"])
        vid = str(variant["id"])
        explanations: list[MatchExplanation] = [
            MatchExplanation(factor="category", status="matched", detail="Compatible furniture category.")
        ]

        # Collect product & variant public attribute text tokens.
        attr_text_parts: list[str] = []
        for row in snap.prod_attrs_by_product.get(pid, ()):
            defn = snap.attr_defs.get(str(row.get("attribute_id") or ""))
            if defn:
                disp = format_attribute_value(defn, row)
                if disp:
                    attr_text_parts.append(disp.lower())
        for row in snap.var_attrs_by_variant.get(vid, ()):
            defn = snap.attr_defs.get(str(row.get("attribute_id") or ""))
            if defn:
                disp = format_attribute_value(defn, row)
                if disp:
                    attr_text_parts.append(disp.lower())
        attr_blob = " ".join(attr_text_parts)

        weighted_hits = Decimal("0")
        evidenced_weight = Decimal("0")

        # 1. Color (0.20) — checked strictly on this variant!
        v_color = str(variant.get("color_name") or "").strip().lower()
        if detected_obj.dominant_colors and v_color:
            evidenced_weight += RANKING_WEIGHTS["color"]
            if any(c in v_color or v_color in c for c in detected_obj.dominant_colors):
                weighted_hits += RANKING_WEIGHTS["color"]
                explanations.append(MatchExplanation(factor="color", status="matched", detail=f"Similar color ({variant.get('color_name')})."))
            else:
                explanations.append(MatchExplanation(factor="color", status="warning", detail=f"Variant color is {variant.get('color_name')}."))
        else:
            explanations.append(MatchExplanation(factor="color", status="missing", detail="Color evidence unavailable."))

        # 2. Material & finish (0.20)
        mf_targets = set(detected_obj.material_candidates) | set(detected_obj.finish_candidates)
        if mf_targets and attr_blob:
            evidenced_weight += RANKING_WEIGHTS["material_finish"]
            hits = [t for t in mf_targets if t in attr_blob]
            if hits:
                weighted_hits += RANKING_WEIGHTS["material_finish"]
                explanations.append(MatchExplanation(factor="material_finish", status="matched", detail=f"Recorded material/finish compatibility ({', '.join(sorted(hits))})."))
            else:
                explanations.append(MatchExplanation(factor="material_finish", status="warning", detail="Recorded materials differ from detected cues."))
        else:
            explanations.append(MatchExplanation(factor="material_finish", status="missing", detail="Material/finish evidence unavailable."))

        # 3. Shape (0.20)
        desc_blob = f"{prod.get('name') or ''} {prod.get('short_description') or ''} {attr_blob}".lower()
        if detected_obj.shape and desc_blob.strip():
            evidenced_weight += RANKING_WEIGHTS["shape"]
            if detected_obj.shape in desc_blob:
                weighted_hits += RANKING_WEIGHTS["shape"]
                explanations.append(MatchExplanation(factor="shape", status="matched", detail=f"Compatible shape ({detected_obj.shape})."))
            else:
                explanations.append(MatchExplanation(factor="shape", status="warning", detail="Shape not confirmed in catalogue metadata."))
        else:
            explanations.append(MatchExplanation(factor="shape", status="missing", detail="Shape evidence unavailable."))

        # 4. Interior style (0.15)
        p_styles = {str(s["slug"]).lower() for s in snap.styles_by_product.get(pid, ())}
        want_styles = {s.lower() for s in (detected_obj.design_style_candidates or [])} | {
            s.lower() for s in (preferred_style_slugs or [])
        }
        if want_styles and p_styles:
            evidenced_weight += RANKING_WEIGHTS["style"]
            overlap = sorted(want_styles & p_styles)
            if overlap:
                weighted_hits += RANKING_WEIGHTS["style"]
                explanations.append(MatchExplanation(factor="style", status="matched", detail=f"Similar styling ({', '.join(overlap)})."))
            else:
                explanations.append(MatchExplanation(factor="style", status="warning", detail="No overlapping style tags."))
        else:
            explanations.append(MatchExplanation(factor="style", status="missing", detail="Style association unavailable."))

        # 5. Same-variant & same-currency eligible offer for Budget (0.15) & Availability (0.10).
        v_offers = [
            rec.public_offer
            for rec in snap.offers_by_product.get(pid, ())
            if str(rec.public_offer.variant_id) == vid and rec.public_offer.currency == currency
        ]
        v_offers.sort(
            key=lambda o: (
                0 if o.current_price is not None else 1,
                o.current_price if o.current_price is not None else Decimal("999999999999"),
                0 if o.price_freshness == "fresh" else 1,
                str(o.id),
            )
        )
        best_offer = v_offers[0] if v_offers else None
        best_offer_id = best_offer.id if best_offer else None

        if max_budget is not None and best_offer and best_offer.current_price is not None:
            evidenced_weight += RANKING_WEIGHTS["budget"]
            if best_offer.current_price <= max_budget:
                weighted_hits += RANKING_WEIGHTS["budget"]
                explanations.append(MatchExplanation(factor="budget", status="matched", detail=f"Within selected budget ({currency} {best_offer.current_price})."))
            else:
                explanations.append(MatchExplanation(factor="budget", status="warning", detail=f"Exceeds selected budget ({currency} {best_offer.current_price})."))
        elif max_budget is not None:
            explanations.append(MatchExplanation(factor="budget", status="missing", detail="No eligible same-currency price to verify budget."))

        if best_offer:
            evidenced_weight += RANKING_WEIGHTS["availability"]
            if best_offer.availability_status in ("in_stock", "preorder") and best_offer.availability_freshness == "fresh":
                weighted_hits += RANKING_WEIGHTS["availability"]
                explanations.append(MatchExplanation(factor="availability", status="matched", detail="Freshly verified availability."))
            else:
                weighted_hits += RANKING_WEIGHTS["availability"] * Decimal("0.3")
                explanations.append(MatchExplanation(factor="availability", status="warning", detail="Availability not recently verified."))
        else:
            explanations.append(MatchExplanation(factor="availability", status="missing", detail="No eligible verified-domain offer."))

        score = weighted_hits.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
        coverage = evidenced_weight.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)

        # Missing attributes MUST NEVER produce a `strong_candidate` label!
        if coverage < Decimal("0.3500"):
            classification: MatchClassification = "insufficient_evidence"
        elif score >= Decimal("0.6500") and coverage >= Decimal("0.6000"):
            classification = "strong_candidate"
        elif score >= Decimal("0.4000"):
            classification = "similar_candidate"
        else:
            classification = "alternative_candidate"

        return score, coverage, classification, explanations, best_offer_id


class FurnitureMatchRankingService:
    """Ranks deduplicated canonical products deterministically without AI claims."""

    @staticmethod
    def rank_for_object(
        *,
        snap: _Snapshot,
        detected_obj: DetectedFurnitureObject,
        product_cards: dict[str, PublicProductCard],
        currency: SupportedCurrency = "INR",
        max_budget: Decimal | None = None,
        preferred_style_slugs: list[str] | None = None,
        max_candidates: int = 50,
        max_matches: int = 5,
    ) -> list[RankedFurnitureMatch]:
        candidates = CatalogueCandidateService.retrieve_candidates(
            snap, detected_obj, currency=currency, max_candidates=max_candidates
        )
        # Keep strictly the best matching variant per canonical product (zero duplicate products!).
        best_by_product: dict[str, tuple[Decimal, Decimal, MatchClassification, list[MatchExplanation], UUID, UUID | None]] = {}
        for prod, variant in candidates:
            pid = str(prod["id"])
            score, coverage, cls, expl, offer_id = FurnitureMatchingService.score_candidate(
                snap,
                detected_obj,
                prod,
                variant,
                currency=currency,
                max_budget=max_budget,
                preferred_style_slugs=preferred_style_slugs,
            )
            # Enforce strict budget exclusion when max_budget is explicitly provided.
            if max_budget is not None and any(e.factor == "budget" and "Exceeds" in e.detail for e in expl):
                continue
            prev = best_by_product.get(pid)
            if prev is None or (score, coverage) > (prev[0], prev[1]):
                best_by_product[pid] = (score, coverage, cls, expl, UUID(str(variant["id"])), offer_id)

        ordered = sorted(
            best_by_product.items(),
            key=lambda kv: (-kv[1][0], -kv[1][1], kv[0]),
        )[:max_matches]

        now = datetime.now(timezone.utc)
        out: list[RankedFurnitureMatch] = []
        for idx, (pid, (score, coverage, cls, expl, var_id, offer_id)) in enumerate(ordered, start=1):
            card = product_cards.get(pid)
            if card is None:
                continue
            out.append(
                RankedFurnitureMatch(
                    product=card,
                    variant_id=var_id,
                    retailer_offer_id=offer_id,
                    ranking_policy_version=RANKING_POLICY_VERSION,
                    compatibility_score=score,
                    evidence_coverage=coverage,
                    match_classification=cls,
                    explanations=expl,
                    rank=idx,
                    matched_at=now,
                )
            )
        return out


class FurnitureRecognitionOrchestrator:
    """Separates paid recognition runs from free catalogue-only matching refreshes."""

    def __init__(self, recognition_service: FurnitureRecognitionService | None = None) -> None:
        self._rec = recognition_service
        self._cached_runs: dict[tuple[UUID, str, str], FurnitureRecognitionResult] = {}

    def run_or_reuse(
        self,
        *,
        design_id: UUID,
        source_image_identity: str,
        image_bytes: bytes,
        content_type: str,
        active_categories_by_slug: dict[str, dict[str, Any]],
        policy_version: str = RECOGNITION_POLICY_VERSION,
    ) -> tuple[FurnitureRecognitionResult, bool]:
        key = (design_id, source_image_identity, policy_version)
        if key in self._cached_runs:
            return self._cached_runs[key], True
        if self._rec is None:
            raise RuntimeError("AI furniture recognition is disabled or unconfigured.")
        result = self._rec.recognize(
            design_id=design_id,
            image_bytes=image_bytes,
            content_type=content_type,
            source_image_identity=source_image_identity,
            active_categories_by_slug=active_categories_by_slug,
        )
        self._cached_runs[key] = result
        return result, False

    def refresh_matches_only(
        self,
        *,
        snap: _Snapshot,
        recognition_result: FurnitureRecognitionResult,
        product_cards: dict[str, PublicProductCard],
        currency: SupportedCurrency = "INR",
        max_budget: Decimal | None = None,
        preferred_style_slugs: list[str] | None = None,
        max_candidates: int = 50,
        max_matches: int = 5,
    ) -> dict[str, list[RankedFurnitureMatch]]:
        """Re-ranks catalogue alternatives without invoking any paid vision provider."""
        return {
            obj.object_id: FurnitureMatchRankingService.rank_for_object(
                snap=snap,
                detected_obj=obj,
                product_cards=product_cards,
                currency=currency,
                max_budget=max_budget,
                preferred_style_slugs=preferred_style_slugs,
                max_candidates=max_candidates,
                max_matches=max_matches,
            )
            for obj in recognition_result.detected_objects
        }
