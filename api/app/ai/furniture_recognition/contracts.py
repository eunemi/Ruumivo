"""Strict Pydantic v2 contracts for AI Furniture Recognition & Catalogue Matching (PART 13.12)."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.attributes_offers import SupportedCurrency
from app.schemas.public_catalogue import PublicProductCard

RECOGNITION_SCHEMA_VERSION = "furn-rec-v1.0.0"
RECOGNITION_POLICY_VERSION = "rec-policy-v1.0.0"
RANKING_POLICY_VERSION = "rank-v1.0.0"

RecognitionStatus = Literal[
    "queued",
    "processing",
    "completed",
    "partial",
    "failed",
    "cancelled",
]
VisibilityStatus = Literal["visible", "partial", "uncertain"]
OcclusionStatus = Literal["none", "partial", "heavy", "unknown"]
MatchClassification = Literal[
    "strong_candidate",
    "similar_candidate",
    "alternative_candidate",
    "insufficient_evidence",
]


class NormalizedBoundingBox(BaseModel):
    """Normalized relative coordinates `[0, 1]` with strict bounds checks (no fabricated defaults)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    x: float = Field(ge=0.0, le=1.0)
    y: float = Field(ge=0.0, le=1.0)
    width: float = Field(gt=0.0, le=1.0)
    height: float = Field(gt=0.0, le=1.0)

    @model_validator(mode="after")
    def _v_in_frame(self) -> NormalizedBoundingBox:
        if self.x + self.width > 1.0001 or self.y + self.height > 1.0001:
            raise ValueError("Bounding box exceeds normalized frame boundary (0..1).")
        return self


class DetectedFurnitureObject(BaseModel):
    """Observed/inferred furniture object without fabricated SKUs, physical sizes, or probabilities."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    object_id: str = Field(min_length=1, max_length=64)
    object_label: str = Field(min_length=1, max_length=120)
    category_id: UUID | None = None
    category_candidates: list[str] = Field(default_factory=list, max_length=5)
    object_description: str | None = Field(default=None, max_length=500)
    dominant_colors: list[str] = Field(default_factory=list, max_length=6)
    material_candidates: list[str] = Field(default_factory=list, max_length=6)
    finish_candidates: list[str] = Field(default_factory=list, max_length=6)
    shape: str | None = Field(default=None, max_length=60)
    design_style_candidates: list[str] = Field(default_factory=list, max_length=6)
    relative_size: Literal["compact", "medium", "large", "unknown"] = "unknown"
    bounding_box: NormalizedBoundingBox | None = None
    visibility_status: VisibilityStatus = "visible"
    occlusion_status: OcclusionStatus = "unknown"
    uncertainty_notes: list[str] = Field(default_factory=list, max_length=8)


class FurnitureRecognitionResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: str = RECOGNITION_SCHEMA_VERSION
    generated_design_id: UUID
    source_image_identity: str = Field(min_length=8, max_length=256)
    provider: str = Field(min_length=2, max_length=80)
    model: str = Field(min_length=2, max_length=80)
    recognition_status: RecognitionStatus
    detected_objects: list[DetectedFurnitureObject] = Field(default_factory=list, max_length=50)
    analysis_limitations: list[str] = Field(default_factory=list)
    created_at: datetime


class MatchExplanation(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    factor: str
    status: Literal["matched", "partial", "missing", "warning"]
    detail: str


class RankedFurnitureMatch(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    product: PublicProductCard
    variant_id: UUID
    retailer_offer_id: UUID | None = None
    ranking_policy_version: str = RANKING_POLICY_VERSION
    compatibility_score: Decimal = Field(ge=Decimal("0"), le=Decimal("1"))
    evidence_coverage: Decimal = Field(ge=Decimal("0"), le=Decimal("1"))
    match_classification: MatchClassification
    explanations: list[MatchExplanation] = Field(default_factory=list)
    rank: int = Field(ge=1, le=20)
    matched_at: datetime


class FurnitureRecognitionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    consent_accepted: bool = False
    idempotency_key: str | None = Field(default=None, min_length=8, max_length=128)


class FurnitureMatchesRefreshRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    currency: SupportedCurrency = "INR"
    max_budget: Decimal | None = Field(default=None, ge=Decimal("0"))
    preferred_style_slugs: list[str] = Field(default_factory=list, max_length=8)


class FurnitureObjectMatchesResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    design_id: UUID
    object: DetectedFurnitureObject
    matches: list[RankedFurnitureMatch] = Field(default_factory=list)
    classification_note: str = (
        "Catalogue alternatives use attribute-based deterministic matching — "
        "not exact product identification or image embedding similarity."
    )


class FurnitureRecognitionRunResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    run_id: UUID | None = None
    design_id: UUID
    status: RecognitionStatus | Literal["unavailable", "not_started"]
    provider: str | None = None
    model: str | None = None
    recognition_policy_version: str = RECOGNITION_POLICY_VERSION
    object_count: int = 0
    analysis_limitations: list[str] = Field(default_factory=list)
    reused_cached_run: bool = False
    created_at: datetime | None = None
    completed_at: datetime | None = None
