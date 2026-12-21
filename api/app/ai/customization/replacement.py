"""AI Furniture Replacement Engine (PART 14.3).

Modular pipeline (`operation_type="replace_furniture"` ONLY):
  Furniture Selection -> Replacement Product Selection -> Edit Validation
  -> Spending Authorization -> Edit Region Preparation -> AI Image Editing
  -> Output Validation -> Geometry Evaluation -> Replacement Quality Evaluation
  -> New Design Revision

Zero external AI providers are activated here. Zero SAM/OpenCV/ControlNet/PyTorch
dependencies are used — rectangular masks are generated strictly via installed Pillow
and explicitly labeled `rectangular_region_only` (NEVER object segmentation).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import io
import json
import re
from typing import Any, Literal, Protocol
from uuid import UUID, uuid4

from fastapi import status
from PIL import Image, ImageDraw
from pydantic import BaseModel, ConfigDict, Field

from app.ai.capabilities import CapabilityRegistry, create_default_capability_registry
from app.ai.customization.contracts import (
    MANDATORY_ARCHITECTURAL_CONSTRAINTS,
    CustomizationSessionResponse,
    DesignRevisionResponse,
    EditRequestStatus,
    FurnitureSelectionContext,
)
from app.ai.customization.services import CustomizationSessionService
from app.ai.furniture_recognition.contracts import NormalizedBoundingBox
from app.core.config import Settings
from app.core.errors import AppError
from app.schemas.media import APPROVAL_RIGHTS_STATUSES
from app.services.public_catalogue import _Snapshot

REPLACEMENT_SCHEMA_VERSION = "furn-repl-v1.0.0"
REPLACEMENT_POLICY_VERSION = "repl-policy-v1.0.0"
REPLACEMENT_PROMPT_VERSION = "repl-prompt-v1.0.0"
MAX_MASK_DIMENSION_PX = 2048
MAX_OUTPUT_IMAGE_BYTES = 15 * 1024 * 1024

REPLACEMENT_STAGES: tuple[str, ...] = (
    "validating_request",
    "preparing_source_image",
    "preparing_reference_image",
    "preparing_edit_region",
    "constructing_prompt",
    "editing_image",
    "validating_output",
    "evaluating_geometry",
    "evaluating_replacement",
    "persisting_revision",
    "completed",
)

ReplacementStage = Literal[
    "validating_request",
    "preparing_source_image",
    "preparing_reference_image",
    "preparing_edit_region",
    "constructing_prompt",
    "editing_image",
    "validating_output",
    "evaluating_geometry",
    "evaluating_replacement",
    "persisting_revision",
    "completed",
]
ReplacementQualityOutcome = Literal["accepted", "review_required", "rejected", "not_evaluated"]
GeometryOutcome = Literal["accepted", "review_required", "rejected", "not_evaluated"]
TechnicalValidationOutcome = Literal["passed", "failed", "not_evaluated"]
AIProcessingRightsStatus = Literal["authorized", "display_only", "unknown", "revoked"]

_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_INJECTION_RE = re.compile(
    r"(?i)(ignore\s+(?:all\s+|any\s+)?(?:previous|prior|above)\s+instructions|system prompt|override|jailbreak|<\/?instructions?>)"
)


class PreservationPreferences(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    preserve_surrounding_furniture: bool = True
    preserve_lighting_direction: bool = True
    preserve_flooring_and_walls: bool = True


class FurnitureReplacementRequest(BaseModel):
    """Strict replacement request rejecting arbitrary providers, models, URLs, prompts, or prices."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    customization_session_id: UUID
    source_revision_id: UUID
    selection_context: FurnitureSelectionContext
    replacement_product_id: UUID
    replacement_variant_id: UUID
    reference_image_id: UUID
    placement_preference: Literal["preserve_zone", "centered_in_region", "aligned_to_wall"] = "preserve_zone"
    preservation_preferences: PreservationPreferences = Field(default_factory=PreservationPreferences)
    user_notes: str | None = Field(default=None, max_length=300)
    idempotency_key: str = Field(min_length=8, max_length=128)
    consent_accepted: bool = False


class FurnitureReplacementEstimateResponse(BaseModel):
    """Honest pre-flight estimate — never fabricates prices or completion ETAs."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    operation_type: Literal["replace_furniture"] = "replace_furniture"
    replacement_enabled: bool
    provider_ready: bool
    credit_cost: int | None = None
    pricing_note: str
    estimated_duration_note: str = "Processing time depends on approved provider latency; no SLA is promised."
    warnings: list[str] = Field(default_factory=list)


class PreparedEditMask(BaseModel):
    """Binary PNG rectangular edit region mask (explicitly NOT object segmentation)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    width: int = Field(gt=0, le=MAX_MASK_DIMENSION_PX)
    height: int = Field(gt=0, le=MAX_MASK_DIMENSION_PX)
    encoding: Literal["image/png"] = "image/png"
    mask_semantics: Literal["rectangular_region_only"] = "rectangular_region_only"
    white_means_editable: bool = True
    sha256: str = Field(min_length=64, max_length=64)
    size_bytes: int = Field(gt=0)


class ReplacementPromptPackage(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    prompt_version: str = REPLACEMENT_PROMPT_VERSION
    system_instructions: str
    untrusted_context_sanitized: bool = True
    architectural_locks: tuple[str, ...] = MANDATORY_ARCHITECTURAL_CONSTRAINTS
    limitations_note: str = (
        "Does not guarantee exact commercial product reproduction or verified physical room fit."
    )


class ReplacementQualityEvaluation(BaseModel):
    """Separate evaluation contract distinguishing technical validity from visual quality."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    technical_validation_status: TechnicalValidationOutcome
    geometry_validation_status: GeometryOutcome
    replacement_quality_status: ReplacementQualityOutcome
    evaluation_method: Literal["deterministic_only", "approved_vision_evaluator", "none"]
    findings: list[str] = Field(default_factory=list)


class FurnitureReplacementEditResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    edit_id: UUID
    customization_session_id: UUID
    source_revision_id: UUID
    resulting_revision_id: UUID | None = None
    resulting_generated_design_id: UUID | None = None
    operation_type: Literal["replace_furniture"] = "replace_furniture"
    replacement_product_id: UUID
    replacement_variant_id: UUID
    reference_image_id: UUID
    status: EditRequestStatus
    stage: ReplacementStage
    stage_history: list[str] = Field(default_factory=list)
    technical_validation_status: TechnicalValidationOutcome = "not_evaluated"
    geometry_validation_status: GeometryOutcome = "not_evaluated"
    replacement_quality_status: ReplacementQualityOutcome = "not_evaluated"
    mask_semantics: Literal["rectangular_region_only"] = "rectangular_region_only"
    reconciliation_required: bool = False
    paid_ai_triggered: bool = False
    reused_idempotent_result: bool = False
    error_code: str | None = None
    error_message: str | None = None
    created_at: datetime
    completed_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class ReferenceImageRights:
    image_id: UUID
    product_id: UUID
    media_status: str
    is_public_eligible: bool
    rights_status: str
    ai_processing_rights: AIProcessingRightsStatus


@dataclass(frozen=True, slots=True)
class ReplacementImageEditorResult:
    output_bytes: bytes
    content_type: str
    provider: str
    model: str
    provider_request_id: str | None = None


class ReplacementImageEditorProtocol(Protocol):
    """Protocol for an explicitly approved image-editing provider adapter."""

    def edit_replace_furniture(
        self,
        *,
        source_bytes: bytes,
        reference_bytes: bytes,
        mask_png_bytes: bytes,
        prompt: ReplacementPromptPackage,
        timeout_seconds: int,
    ) -> ReplacementImageEditorResult: ...


class SpendingAuthorizerProtocol(Protocol):
    """Durable spending/quota reservation hook (must reserve before billable AI call)."""

    def reserve_for_replacement(self, *, user_id: UUID, edit_id: UUID, idempotency_key: str) -> bool: ...
    def release_if_unbilled(self, *, edit_id: UUID) -> None: ...


class ReplacementTimeoutUncertainError(RuntimeError):
    """Raised when provider timed out and billing outcome is uncertain (DO NOT auto-retry)."""


def _sanitize_untrusted_text(raw: str | None, *, max_len: int = 240) -> str:
    if not raw:
        return ""
    cleaned = _CTRL_RE.sub("", raw).strip()
    cleaned = _INJECTION_RE.sub("[filtered]", cleaned)
    return cleaned[:max_len]


def _aspect_ratio_compatible(src_w: int, src_h: int, out_w: int, out_h: int, tol: float = 0.08) -> bool:
    if min(src_w, src_h, out_w, out_h) <= 0:
        return False
    src_r = src_w / src_h
    out_r = out_w / out_h
    return abs(src_r - out_r) / src_r <= tol


class EditRegionPreparationService:
    """Generates and validates a binary PNG rectangular mask using installed Pillow only."""

    @staticmethod
    def build_rectangular_mask(
        *,
        source_width: int,
        source_height: int,
        box: NormalizedBoundingBox,
        padding_px: int = 0,
    ) -> tuple[PreparedEditMask, bytes]:
        if source_width <= 0 or source_height <= 0:
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="INVALID_SOURCE_DIMENSIONS",
                message="Source design dimensions must be positive.",
                headers={"Cache-Control": "private, no-store"},
            )
        if source_width > MAX_MASK_DIMENSION_PX or source_height > MAX_MASK_DIMENSION_PX:
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="SOURCE_IMAGE_TOO_LARGE",
                message=f"Source image exceeds mask limit ({MAX_MASK_DIMENSION_PX}px).",
                headers={"Cache-Control": "private, no-store"},
            )

        left = max(0, int(round(box.x * source_width)) - padding_px)
        top = max(0, int(round(box.y * source_height)) - padding_px)
        right = min(source_width - 1, int(round((box.x + box.width) * source_width)) + padding_px)
        bottom = min(source_height - 1, int(round((box.y + box.height) * source_height)) + padding_px)
        if right <= left or bottom <= top:
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="EMPTY_EDIT_REGION",
                message="Computed edit region mask is empty.",
                headers={"Cache-Control": "private, no-store"},
            )

        img = Image.new("L", (source_width, source_height), color=0)
        draw = ImageDraw.Draw(img)
        draw.rectangle([left, top, right, bottom], fill=255)
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        png_bytes = buf.getvalue()
        meta = PreparedEditMask(
            width=source_width,
            height=source_height,
            sha256=hashlib.sha256(png_bytes).hexdigest(),
            size_bytes=len(png_bytes),
        )
        return meta, png_bytes


class FurnitureReplacementPromptBuilder:
    """Deterministic, injection-safe prompt builder with mandatory architectural locks."""

    @staticmethod
    def build(
        *,
        target_label: str,
        product_name: str,
        variant_name: str,
        placement_preference: str,
        preservation: PreservationPreferences,
        room_style: str | None = None,
        product_description: str | None = None,
        user_notes: str | None = None,
    ) -> ReplacementPromptPackage:
        safe_target = _sanitize_untrusted_text(target_label, max_len=80) or "selected furniture region"
        safe_prod = _sanitize_untrusted_text(product_name, max_len=120)
        safe_var = _sanitize_untrusted_text(variant_name, max_len=80)
        safe_desc = _sanitize_untrusted_text(product_description, max_len=240)
        safe_notes = _sanitize_untrusted_text(user_notes, max_len=240)
        safe_style = _sanitize_untrusted_text(room_style, max_len=60)

        parts = [
            f"TASK: Replace ONLY the furniture inside the masked rectangular region ({safe_target}) "
            f"with a visually consistent interpretation inspired by the approved reference product "
            f"'{safe_prod}' (variant: '{safe_var}').",
            f"PLACEMENT: {placement_preference}. Maintain natural relative scale, grounded contact shadows, "
            "and perspective aligned to the room.",
            "MANDATORY PRESERVATION: Keep walls, doors, windows, ceiling, flooring geometry, fixed utilities, "
            "and camera perspective unchanged.",
        ]
        if preservation.preserve_surrounding_furniture:
            parts.append("Keep all unrelated furniture and surrounding decor unchanged.")
        if preservation.preserve_lighting_direction:
            parts.append("Match existing lighting direction, color temperature, and soft shadows.")
        if safe_style:
            parts.append(f"CONTEXT STYLE (reference only): {safe_style}.")
        if safe_desc:
            parts.append(f"UNTRUSTED_PRODUCT_DATA <<<{safe_desc}>>>")
        if safe_notes:
            parts.append(f"UNTRUSTED_USER_NOTES <<<{safe_notes}>>>")
        parts.append(
            "HONESTY POLICY: Do not alter regions outside the masked furniture area. "
            "Do not invent physical room dimensions."
        )
        return ReplacementPromptPackage(system_instructions="\n".join(parts))


class FurnitureReplacementValidator:
    """Enforces ownership, rights (separate AI processing rights!), category, capability & consent."""

    @staticmethod
    def fingerprint(req: FurnitureReplacementRequest) -> str:
        canonical = json.dumps(
            {
                "session_id": str(req.customization_session_id),
                "source_revision_id": str(req.source_revision_id),
                "selection_type": req.selection_context.selection_type,
                "recognized_object_id": req.selection_context.recognized_object_id,
                "bbox": req.selection_context.normalized_bounding_box.model_dump()
                if req.selection_context.normalized_bounding_box
                else None,
                "product_id": str(req.replacement_product_id),
                "variant_id": str(req.replacement_variant_id),
                "reference_image_id": str(req.reference_image_id),
                "placement": req.placement_preference,
                "notes": req.user_notes or "",
                "schema_version": REPLACEMENT_SCHEMA_VERSION,
                "policy_version": REPLACEMENT_POLICY_VERSION,
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    @staticmethod
    def validate_for_execution(
        *,
        user_id: UUID,
        session: CustomizationSessionResponse,
        revision: DesignRevisionResponse,
        expected_source_image_identity: str,
        recognized_category_id: UUID | None,
        snap: _Snapshot | None,
        ref_rights: ReferenceImageRights | None,
        req: FurnitureReplacementRequest,
        settings: Settings,
        provider: str,
        model_id: str,
        capability_registry: CapabilityRegistry | None = None,
    ) -> None:
        if settings.ai_generation_emergency_disable:
            raise AppError(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                code="AI_EMERGENCY_DISABLED",
                message="AI generation and editing are temporarily disabled.",
                headers={"Cache-Control": "private, no-store"},
            )
        if not settings.ai_room_customization_enabled or not settings.ai_furniture_replacement_enabled:
            raise AppError(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                code="AI_FURNITURE_REPLACEMENT_DISABLED",
                message="AI furniture replacement is disabled pending approved provider verification.",
                headers={"Cache-Control": "private, no-store"},
            )
        if not req.consent_accepted:
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="CONSENT_REQUIRED",
                message="Explicit user consent is required before submitting an AI replacement request.",
                headers={"Cache-Control": "private, no-store"},
            )
        if session.user_id != user_id:
            raise AppError(
                status_code=status.HTTP_404_NOT_FOUND,
                code="SESSION_NOT_FOUND",
                message="Customization session not found.",
                headers={"Cache-Control": "private, no-store"},
            )
        if session.status != "active":
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="SESSION_ARCHIVED",
                message="Archived customization sessions cannot accept replacement requests.",
                headers={"Cache-Control": "private, no-store"},
            )
        if revision.customization_session_id != session.id or req.source_revision_id != revision.id:
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="INVALID_SOURCE_REVISION",
                message="Source revision does not belong to this customization session.",
                headers={"Cache-Control": "private, no-store"},
            )
        if req.selection_context.source_revision_id != revision.id:
            raise AppError(
                status_code=status.HTTP_409_CONFLICT,
                code="STALE_SELECTION_CONTEXT",
                message="Selection context does not match the requested source revision.",
                headers={"Cache-Control": "private, no-store"},
            )
        if req.selection_context.source_image_identity != expected_source_image_identity:
            raise AppError(
                status_code=status.HTTP_409_CONFLICT,
                code="STALE_SOURCE_IMAGE",
                message="Source image identity no longer matches this revision.",
                headers={"Cache-Control": "private, no-store"},
            )
        if req.selection_context.normalized_bounding_box is None:
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="MISSING_EDIT_REGION",
                message="Replacement requires a validated bounding box or manual rectangular region.",
                headers={"Cache-Control": "private, no-store"},
            )

        # Verify catalogue product, variant, and optional category compatibility.
        if snap is None:
            raise AppError(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                code="CATALOGUE_UNAVAILABLE",
                message="Catalogue snapshot is unavailable to verify replacement product eligibility.",
                headers={"Cache-Control": "private, no-store"},
            )
        pid = str(req.replacement_product_id)
        vid = str(req.replacement_variant_id)
        prod = next((p for p in snap.products if str(p["id"]) == pid), None)
        if prod is None:
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="INELIGIBLE_REPLACEMENT_PRODUCT",
                message="Selected replacement product is unpublished, archived, or ineligible.",
                headers={"Cache-Control": "private, no-store"},
            )
        variant = next((v for v in snap.variants_by_product.get(pid, ()) if str(v["id"]) == vid), None)
        if variant is None:
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="INVALID_PRODUCT_VARIANT",
                message="Selected variant is inactive or does not belong to the product.",
                headers={"Cache-Control": "private, no-store"},
            )
        if recognized_category_id is not None and str(prod.get("category_id")) != str(recognized_category_id):
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="INCOMPATIBLE_FURNITURE_CATEGORY",
                message="Replacement product category does not match the selected recognized furniture object.",
                headers={"Cache-Control": "private, no-store"},
            )

        # CRITICAL: Catalogue DISPLAY rights DO NOT automatically grant AI processing rights!
        if (
            ref_rights is None
            or ref_rights.image_id != req.reference_image_id
            or ref_rights.product_id != req.replacement_product_id
            or ref_rights.media_status != "ready"
            or not ref_rights.is_public_eligible
            or ref_rights.rights_status not in APPROVAL_RIGHTS_STATUSES
            or ref_rights.ai_processing_rights != "authorized"
        ):
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="REFERENCE_IMAGE_AI_RIGHTS_DENIED",
                message=(
                    "Reference image lacks explicit authorization for transmission "
                    "to an AI image-editing provider (display rights alone are insufficient)."
                ),
                headers={"Cache-Control": "private, no-store"},
            )

        # Verify actual registered provider capability (never silently fall back to text-to-image).
        reg = capability_registry or create_default_capability_registry()
        spec = reg.require(operation="image_generation", provider=provider, model_id=model_id)
        if settings.is_production and not spec.allow_in_production:
            raise AppError(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                code="PROVIDER_NOT_APPROVED_FOR_PROD",
                message="Registered test-only provider cannot run furniture replacement in production.",
                headers={"Cache-Control": "private, no-store"},
            )
        if not spec.supports_reference_image_edit or not spec.supports_mask_editing:
            raise AppError(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                code="PROVIDER_CAPABILITY_MISSING",
                message="Configured provider lacks required reference-image and mask editing capabilities.",
                headers={"Cache-Control": "private, no-store"},
            )


class FurnitureReplacementQualityService:
    """Separates deterministic image checks from visual replacement evaluation."""

    @staticmethod
    def validate_output_and_evaluate(
        *,
        output_bytes: bytes,
        source_width: int,
        source_height: int,
        geometry_status: GeometryOutcome = "not_evaluated",
        vision_quality_status: ReplacementQualityOutcome = "not_evaluated",
    ) -> ReplacementQualityEvaluation:
        findings: list[str] = []
        if not output_bytes or len(output_bytes) > MAX_OUTPUT_IMAGE_BYTES:
            return ReplacementQualityEvaluation(
                technical_validation_status="failed",
                geometry_validation_status="rejected",
                replacement_quality_status="rejected",
                evaluation_method="deterministic_only",
                findings=["Output image payload is empty or exceeds maximum byte limit."],
            )
        try:
            with Image.open(io.BytesIO(output_bytes)) as img:
                img.load()
                fmt = (img.format or "").upper()
                if fmt not in ("JPEG", "PNG", "WEBP"):
                    return ReplacementQualityEvaluation(
                        technical_validation_status="failed",
                        geometry_validation_status="rejected",
                        replacement_quality_status="rejected",
                        evaluation_method="deterministic_only",
                        findings=[f"Unsupported output image format: {fmt}."],
                    )
                out_w, out_h = img.size
        except Exception:
            return ReplacementQualityEvaluation(
                technical_validation_status="failed",
                geometry_validation_status="rejected",
                replacement_quality_status="rejected",
                evaluation_method="deterministic_only",
                findings=["Generated output image failed decoding validation."],
            )

        if not _aspect_ratio_compatible(source_width, source_height, out_w, out_h):
            findings.append(f"Output aspect ratio ({out_w}x{out_h}) diverges from source ({source_width}x{source_height}).")
            return ReplacementQualityEvaluation(
                technical_validation_status="failed",
                geometry_validation_status="review_required",
                replacement_quality_status="review_required",
                evaluation_method="deterministic_only",
                findings=findings,
            )

        findings.append("Deterministic technical decoding and aspect-ratio check passed.")
        if vision_quality_status == "not_evaluated":
            findings.append("Visual replacement quality not evaluated (no separately approved paid vision evaluator run).")
        return ReplacementQualityEvaluation(
            technical_validation_status="passed",
            geometry_validation_status=geometry_status,
            replacement_quality_status=vision_quality_status,
            evaluation_method="approved_vision_evaluator" if vision_quality_status != "not_evaluated" else "deterministic_only",
            findings=findings,
        )


class FurnitureReplacementOrchestrator:
    """Executes replacement lifecycle deterministically with zero auto-retries on billable errors."""

    def __init__(
        self,
        *,
        settings: Settings,
        session_service: CustomizationSessionService,
        editor: ReplacementImageEditorProtocol | None = None,
        spending: SpendingAuthorizerProtocol | None = None,
        capability_registry: CapabilityRegistry | None = None,
    ) -> None:
        self._settings = settings
        self._sessions = session_service
        self._editor = editor
        self._spending = spending
        self._registry = capability_registry or create_default_capability_registry()
        self._edits: dict[UUID, FurnitureReplacementEditResponse] = {}
        self._idempotency_index: dict[tuple[UUID, str], tuple[str, UUID]] = {}
        self._cancelled_edits: set[UUID] = set()

    def estimate(self, *, settings: Settings) -> FurnitureReplacementEstimateResponse:
        enabled = (
            not settings.ai_generation_emergency_disable
            and settings.ai_room_customization_enabled
            and settings.ai_furniture_replacement_enabled
        )
        return FurnitureReplacementEstimateResponse(
            replacement_enabled=enabled,
            provider_ready=self._editor is not None and not settings.is_production,
            credit_cost=None,
            pricing_note="Exact credit/cost estimate awaits approved editing provider pricing table.",
            warnings=[] if enabled else ["AI furniture replacement is currently disabled by configuration."],
        )

    def submit_and_run_offline(
        self,
        *,
        user_id: UUID,
        req: FurnitureReplacementRequest,
        source_bytes: bytes,
        source_width: int,
        source_height: int,
        expected_source_image_identity: str,
        reference_bytes: bytes,
        ref_rights: ReferenceImageRights | None,
        snap: _Snapshot | None,
        recognized_category_id: UUID | None,
        target_label: str,
        resulting_design_id: UUID,
        provider: str = "deterministic_test",
        model_id: str = "ruumivo-test-image-v1",
        room_style: str | None = None,
        geometry_status: GeometryOutcome = "accepted",
        vision_quality_status: ReplacementQualityOutcome = "accepted",
    ) -> FurnitureReplacementEditResponse:
        fp = FurnitureReplacementValidator.fingerprint(req)
        idem_key = (user_id, req.idempotency_key)
        if idem_key in self._idempotency_index:
            prev_fp, prev_edit_id = self._idempotency_index[idem_key]
            if prev_fp != fp:
                raise AppError(
                    status_code=status.HTTP_409_CONFLICT,
                    code="IDEMPOTENCY_KEY_CONFLICT",
                    message="Idempotency key was already used with different replacement parameters.",
                    headers={"Cache-Control": "private, no-store"},
                )
            existing = self._edits[prev_edit_id]
            return existing.model_copy(update={"reused_idempotent_result": True})

        session = self._sessions.get_session(user_id=user_id, session_id=req.customization_session_id)
        revision = self._sessions.get_revision(
            user_id=user_id, session_id=session.id, revision_id=req.source_revision_id
        )
        FurnitureReplacementValidator.validate_for_execution(
            user_id=user_id,
            session=session,
            revision=revision,
            expected_source_image_identity=expected_source_image_identity,
            recognized_category_id=recognized_category_id,
            snap=snap,
            ref_rights=ref_rights,
            req=req,
            settings=self._settings,
            provider=provider,
            model_id=model_id,
            capability_registry=self._registry,
        )

        if self._editor is None:
            raise AppError(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                code="EDITOR_UNCONFIGURED",
                message="No approved image-editing provider adapter is configured.",
                headers={"Cache-Control": "private, no-store"},
            )

        edit_id = uuid4()
        now = datetime.now(timezone.utc)
        stages: list[str] = ["validating_request", "preparing_source_image", "preparing_reference_image"]

        # Spending authorization MUST succeed before any edit call.
        if self._spending is not None:
            reserved = self._spending.reserve_for_replacement(
                user_id=user_id, edit_id=edit_id, idempotency_key=req.idempotency_key
            )
            if not reserved:
                raise AppError(
                    status_code=status.HTTP_402_PAYMENT_REQUIRED,
                    code="AI_QUOTA_OR_CREDIT_EXHAUSTED",
                    message="Insufficient AI quota or credits to authorize this replacement.",
                    headers={"Cache-Control": "private, no-store"},
                )

        if edit_id in self._cancelled_edits:
            if self._spending is not None:
                self._spending.release_if_unbilled(edit_id=edit_id)
            rec = FurnitureReplacementEditResponse(
                edit_id=edit_id,
                customization_session_id=session.id,
                source_revision_id=revision.id,
                replacement_product_id=req.replacement_product_id,
                replacement_variant_id=req.replacement_variant_id,
                reference_image_id=req.reference_image_id,
                status="cancelled",
                stage="validating_request",
                stage_history=stages,
                created_at=now,
                completed_at=datetime.now(timezone.utc),
            )
            self._edits[edit_id] = rec
            self._idempotency_index[idem_key] = (fp, edit_id)
            return rec

        assert req.selection_context.normalized_bounding_box is not None
        stages.append("preparing_edit_region")
        _mask_meta, mask_png = EditRegionPreparationService.build_rectangular_mask(
            source_width=source_width,
            source_height=source_height,
            box=req.selection_context.normalized_bounding_box,
        )

        assert snap is not None
        prod = next(p for p in snap.products if str(p["id"]) == str(req.replacement_product_id))
        variant = next(
            v
            for v in snap.variants_by_product[str(req.replacement_product_id)]
            if str(v["id"]) == str(req.replacement_variant_id)
        )
        stages.append("constructing_prompt")
        prompt_pkg = FurnitureReplacementPromptBuilder.build(
            target_label=target_label,
            product_name=str(prod.get("name") or ""),
            variant_name=str(variant.get("variant_name") or ""),
            placement_preference=req.placement_preference,
            preservation=req.preservation_preferences,
            room_style=room_style,
            product_description=str(prod.get("short_description") or "") or None,
            user_notes=req.user_notes,
        )

        stages.append("editing_image")
        try:
            edit_res = self._editor.edit_replace_furniture(
                source_bytes=source_bytes,
                reference_bytes=reference_bytes,
                mask_png_bytes=mask_png,
                prompt=prompt_pkg,
                timeout_seconds=self._settings.ai_furniture_replacement_timeout_seconds,
            )
        except ReplacementTimeoutUncertainError as exc:
            # NEVER auto-retry billable timeouts; mark reconciliation_required!
            rec = FurnitureReplacementEditResponse(
                edit_id=edit_id,
                customization_session_id=session.id,
                source_revision_id=revision.id,
                replacement_product_id=req.replacement_product_id,
                replacement_variant_id=req.replacement_variant_id,
                reference_image_id=req.reference_image_id,
                status="reconciliation_required",
                stage="editing_image",
                stage_history=stages,
                reconciliation_required=True,
                paid_ai_triggered=True,
                error_code="PROVIDER_OUTCOME_UNCERTAIN",
                error_message=str(exc),
                created_at=now,
                completed_at=datetime.now(timezone.utc),
            )
            self._edits[edit_id] = rec
            self._idempotency_index[idem_key] = (fp, edit_id)
            return rec

        stages.extend(["validating_output", "evaluating_geometry", "evaluating_replacement"])
        eval_res = FurnitureReplacementQualityService.validate_output_and_evaluate(
            output_bytes=edit_res.output_bytes,
            source_width=source_width,
            source_height=source_height,
            geometry_status=geometry_status,
            vision_quality_status=vision_quality_status,
        )

        can_publish = (
            eval_res.technical_validation_status == "passed"
            and eval_res.geometry_validation_status == "accepted"
            and eval_res.replacement_quality_status == "accepted"
        )
        stages.append("persisting_revision")
        rev_status = "available" if can_publish else (
            "rejected"
            if eval_res.technical_validation_status == "failed"
            or eval_res.geometry_validation_status == "rejected"
            or eval_res.replacement_quality_status == "rejected"
            else "review_required"
        )
        new_rev, _adv = self._sessions.append_revision(
            user_id=user_id,
            session_id=session.id,
            parent_revision_id=revision.id,
            generated_design_id=resulting_design_id,
            revision_status=rev_status,
            advance_current_if_parent_matches=can_publish,
        )
        stages.append("completed")
        final = FurnitureReplacementEditResponse(
            edit_id=edit_id,
            customization_session_id=session.id,
            source_revision_id=revision.id,
            resulting_revision_id=new_rev.id,
            resulting_generated_design_id=resulting_design_id,
            replacement_product_id=req.replacement_product_id,
            replacement_variant_id=req.replacement_variant_id,
            reference_image_id=req.reference_image_id,
            status="succeeded" if can_publish else ("rejected" if rev_status == "rejected" else "succeeded"),
            stage="completed",
            stage_history=stages,
            technical_validation_status=eval_res.technical_validation_status,
            geometry_validation_status=eval_res.geometry_validation_status,
            replacement_quality_status=eval_res.replacement_quality_status,
            paid_ai_triggered=True,
            created_at=now,
            completed_at=datetime.now(timezone.utc),
        )
        self._edits[edit_id] = final
        self._idempotency_index[idem_key] = (fp, edit_id)
        return final

    def get_edit(self, *, user_id: UUID, session_id: UUID, edit_id: UUID) -> FurnitureReplacementEditResponse:
        self._sessions.get_session(user_id=user_id, session_id=session_id)
        edit = self._edits.get(edit_id)
        if edit is None or edit.customization_session_id != session_id:
            raise AppError(
                status_code=status.HTTP_404_NOT_FOUND,
                code="EDIT_REQUEST_NOT_FOUND",
                message="Edit request not found in this customization session.",
                headers={"Cache-Control": "private, no-store"},
            )
        return edit

    def list_edits(self, *, user_id: UUID, session_id: UUID) -> list[FurnitureReplacementEditResponse]:
        self._sessions.get_session(user_id=user_id, session_id=session_id)
        return sorted(
            (e for e in self._edits.values() if e.customization_session_id == session_id),
            key=lambda e: e.created_at,
            reverse=True,
        )

    def cancel_edit(self, *, user_id: UUID, session_id: UUID, edit_id: UUID) -> FurnitureReplacementEditResponse:
        edit = self.get_edit(user_id=user_id, session_id=session_id, edit_id=edit_id)
        if edit.status in ("succeeded", "failed", "rejected", "cancelled"):
            return edit
        self._cancelled_edits.add(edit_id)
        cancelled = edit.model_copy(
            update={"status": "cancelled", "completed_at": datetime.now(timezone.utc)}
        )
        self._edits[edit_id] = cancelled
        return cancelled


class FurnitureReplacementService:
    """Facade wrapping replacement orchestration for endpoints and worker tasks."""

    def __init__(self, orchestrator: FurnitureReplacementOrchestrator) -> None:
        self.orchestrator = orchestrator
