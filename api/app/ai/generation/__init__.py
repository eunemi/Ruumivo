"""Internal AI image generation pipeline package (PART 12.5)."""

from app.ai.generation.artifacts import (
    ManagedTempArtifactStore,
    TempArtifactRunHandle,
    TempArtifactWrite,
)
from app.ai.generation.idempotency import (
    GenerationIdempotencyRecord,
    GenerationIdempotencyState,
    GenerationIdempotencyStore,
    InMemoryGenerationIdempotencyStore,
    compute_generation_operation_fingerprint,
)
from app.ai.generation.image_preparation import (
    compute_aspect_ratio_label,
    prepare_reference_image,
)
from app.ai.generation.output_validation import (
    decode_base64_image_output,
    normalize_remote_image_output,
    validate_generation_outputs,
)
from app.ai.generation.preflight import (
    GenerationPreflightContext,
    validate_generation_preflight,
)
from app.ai.generation.provenance import GenerationProvenance
from app.ai.generation.quality_checks import (
    assess_generated_output_quality,
    mark_duplicate_outputs,
)
from app.ai.generation.schemas import (
    GENERATION_DISCLAIMER,
    GENERATION_PIPELINE_SCHEMA_VERSION,
    AspectRatioCompatibility,
    AttachedGeometrySummary,
    GeneratedOutputItem,
    GenerationPipelineRequest,
    GenerationQualityMetrics,
    GenerationResult,
    GenerationSpendingAuthorization,
    GeometryValidationStatus,
    PreparedReferenceMetadata,
    ProviderSafetyStatus,
    StructuralReviewStatus,
    TechnicalValidationStatus,
    VisualReviewStatus,
)
from app.ai.generation.service import IDEMPOTENCY_POLICY_NOTE, ImageGenerationService

__all__ = [
    "GENERATION_DISCLAIMER",
    "GENERATION_PIPELINE_SCHEMA_VERSION",
    "IDEMPOTENCY_POLICY_NOTE",
    "AspectRatioCompatibility",
    "AttachedGeometrySummary",
    "GeneratedOutputItem",
    "GenerationIdempotencyRecord",
    "GenerationIdempotencyState",
    "GenerationIdempotencyStore",
    "GenerationPipelineRequest",
    "GenerationPreflightContext",
    "GenerationProvenance",
    "GenerationQualityMetrics",
    "GenerationResult",
    "GenerationSpendingAuthorization",
    "GeometryValidationStatus",
    "ImageGenerationService",
    "InMemoryGenerationIdempotencyStore",
    "ManagedTempArtifactStore",
    "PreparedReferenceMetadata",
    "ProviderSafetyStatus",
    "StructuralReviewStatus",
    "TechnicalValidationStatus",
    "TempArtifactRunHandle",
    "TempArtifactWrite",
    "VisualReviewStatus",
    "assess_generated_output_quality",
    "compute_aspect_ratio_label",
    "compute_generation_operation_fingerprint",
    "decode_base64_image_output",
    "mark_duplicate_outputs",
    "normalize_remote_image_output",
    "prepare_reference_image",
    "validate_generation_outputs",
    "validate_generation_preflight",
]
