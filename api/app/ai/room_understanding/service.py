"""Internal RoomAnalysisService orchestrating authorization, image verification, and vision analysis."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal, Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.ai.contracts import VisionAnalysisRequest
from app.ai.errors import (
    AIInvalidInputError,
)
from app.ai.media import validate_trusted_input_image
from app.ai.registry import AIProviderRegistry
from app.ai.room_understanding.instructions import (
    ROOM_ANALYSIS_INSTRUCTION_VERSION,
    build_room_understanding_instructions,
    get_room_analysis_json_schema,
)
from app.ai.room_understanding.provenance import RoomAnalysisProvenance
from app.ai.room_understanding.schemas import (
    ROOM_ANALYSIS_SCHEMA_VERSION,
    DominantColorObservation,
    MandatoryPreservationRule,
    RoomTypeComparison,
    VisionRoomAnalysisOutput,
)
from app.ai.room_understanding.validation import (
    MANDATORY_APPLICATION_PRESERVATION_RULES,
    ROOM_ANALYSIS_DISCLAIMER,
    build_room_type_comparison,
    extract_deterministic_pixel_colors,
    validate_and_normalize_analysis,
)
from app.ai.usage import AIUsageMetadata
from app.core.config import Settings
from app.core.errors import (
    AuthorizationForbiddenError,
    ImageStateConflictError,
    ProjectNotFoundError,
    ProjectStateConflictError,
    RoomImageNotFoundError,
    RoomNotFoundError,
)
from app.core.logging import get_logger
from app.integrations.storage import is_valid_owned_room_image_path
from app.schemas.projects import ProjectResponse
from app.schemas.rooms import RoomResponse

_logger = get_logger("ruumivo.api.ai.room_understanding")


class RoomImageByteSource(Protocol):
    """Approved backend storage reader returning private room bytes (never arbitrary URLs)."""

    async def read_room_image_bytes(
        self,
        *,
        user_id: UUID,
        project_id: UUID,
        room_id: UUID,
        object_path: str,
    ) -> bytes: ...


class RoomAnalysisContext(BaseModel):
    """Authorized request context supplied by trusted API or future worker orchestration."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    request_id: str
    user_id: UUID
    project: ProjectResponse
    room: RoomResponse
    has_verified_ai_consent: bool = False
    consent_policy_version: str | None = None
    expected_source_sha256: str | None = None
    timeout_seconds: float | None = None


class RoomAnalysisResult(BaseModel):
    """Complete immutable output combining validated observations, app rules, pixels, and provenance."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal["1.0.0"] = ROOM_ANALYSIS_SCHEMA_VERSION
    analysis: VisionRoomAnalysisOutput
    room_type_comparison: RoomTypeComparison
    mandatory_preservation_rules: tuple[MandatoryPreservationRule, ...]
    deterministic_pixel_colors: tuple[DominantColorObservation, ...]
    disclaimer: str
    provenance: RoomAnalysisProvenance
    usage: AIUsageMetadata


class RoomAnalysisService:
    """Stateless, session-free room analysis service safe for both API services and RQ workers."""

    def __init__(
        self,
        *,
        settings: Settings,
        provider_registry: AIProviderRegistry,
        image_source: RoomImageByteSource,
    ) -> None:
        self._settings = settings
        self._registry = provider_registry
        self._image_source = image_source

    def _verify_authorization_and_prereqs(
        self,
        context: RoomAnalysisContext,
    ) -> str:
        """Enforces ownership, archived state, consent, and active canonical photo before AI calls."""
        if context.project.user_id != context.user_id:
            raise ProjectNotFoundError()

        if context.room.project_id != context.project.id:
            raise RoomNotFoundError()

        if context.project.status == "archived":
            raise ProjectStateConflictError(
                message="Archived projects are read-only and cannot initiate AI room analysis."
            )

        object_path = context.room.original_image_path
        if not object_path or not is_valid_owned_room_image_path(
            object_path,
            user_id=context.user_id,
            project_id=context.project.id,
            room_id=context.room.id,
        ):
            raise RoomImageNotFoundError(
                message="Room must have an active verified photograph before analysis."
            )

        if not context.has_verified_ai_consent:
            raise AuthorizationForbiddenError(
                code="ai_consent_required",
                message="Explicit AI photograph processing consent is required before room analysis.",
            )

        return object_path

    async def analyze_room(
        self,
        context: RoomAnalysisContext,
    ) -> RoomAnalysisResult:
        """Validates room ownership/consent/photo integrity, runs vision analysis, and attaches provenance."""
        object_path = self._verify_authorization_and_prereqs(context)

        # Resolve configured vision provider early so disabled/unapproved configs fail before storage IO.
        vision_provider = self._registry.get_vision_provider()

        raw_bytes = await self._image_source.read_room_image_bytes(
            user_id=context.user_id,
            project_id=context.project.id,
            room_id=context.room.id,
            object_path=object_path,
        )
        trusted_image = validate_trusted_input_image(
            raw_bytes,
            settings=self._settings,
            capability_max_bytes=vision_provider.capabilities.max_input_image_bytes,
            require_stripped_metadata=True,
        )

        if (
            context.expected_source_sha256 is not None
            and trusted_image.sha256 != context.expected_source_sha256.lower()
        ):
            raise ImageStateConflictError(
                message="Room photograph changed before analysis started; source hash mismatch."
            )

        effective_timeout = (
            min(context.timeout_seconds, self._settings.ai_request_timeout_seconds)
            if context.timeout_seconds is not None
            else self._settings.ai_request_timeout_seconds
        )
        if effective_timeout <= 0:
            raise AIInvalidInputError(message="Room analysis timeout must be positive.")

        instructions = build_room_understanding_instructions(
            room_type_hint=context.room.room_type
        )
        request = VisionAnalysisRequest(
            request_id=context.request_id,
            image=trusted_image,
            instructions=instructions,
            response_json_schema=get_room_analysis_json_schema(),
            model_id=vision_provider.capabilities.model_id,
            timeout_seconds=effective_timeout,
            temperature=0.0,
        )

        response = await vision_provider.analyze_room(request)
        validated_output = validate_and_normalize_analysis(
            response.structured_output,
            provider=response.provider,
            model_id=response.model_id,
            provider_request_id=response.provider_request_id,
        )
        pixel_colors = extract_deterministic_pixel_colors(trusted_image)
        room_comparison = build_room_type_comparison(
            user_selected_room_type=context.room.room_type,
            output=validated_output,
        )

        provenance = RoomAnalysisProvenance(
            analysis_schema_version=ROOM_ANALYSIS_SCHEMA_VERSION,
            analysis_instruction_version=ROOM_ANALYSIS_INSTRUCTION_VERSION,
            provider=response.provider,
            model_id=response.model_id,
            source_image_path=object_path,
            source_image_sha256=trusted_image.sha256,
            source_image_width=trusted_image.width,
            source_image_height=trusted_image.height,
            provider_request_id=response.provider_request_id,
            analyzed_at=datetime.now(tz=UTC),
            processing_duration_ms=response.duration_ms,
            is_simulated=response.is_simulated,
        )

        _logger.info(
            "Room understanding analysis completed (project_id=%s, room_id=%s, "
            "provider=%s, model=%s, suitability=%s, simulated=%s, sha256_prefix=%s)",
            context.project.id,
            context.room.id,
            provenance.provider,
            provenance.model_id,
            validated_output.image_quality.suitability,
            provenance.is_simulated,
            provenance.source_image_sha256[:12],
        )

        return RoomAnalysisResult(
            analysis=validated_output,
            room_type_comparison=room_comparison,
            mandatory_preservation_rules=MANDATORY_APPLICATION_PRESERVATION_RULES,
            deterministic_pixel_colors=pixel_colors,
            disclaimer=ROOM_ANALYSIS_DISCLAIMER,
            provenance=provenance,
            usage=response.usage,
        )
