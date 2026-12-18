"""Abstract provider interfaces and safe bounded timeout/retry orchestration."""

from __future__ import annotations

from abc import ABC, abstractmethod
import asyncio
from collections.abc import Awaitable, Callable
import logging
import time
from typing import TypeVar

from app.ai.capabilities import ModelCapabilitySpec
from app.ai.contracts import (
    ImageGenerationRequest,
    ImageGenerationResponse,
    VisionAnalysisRequest,
    VisionAnalysisResponse,
    validate_request_has_no_remote_urls,
)
from app.ai.errors import (
    AIDisabledError,
    AIError,
    AIInvalidInputError,
    AIModelUnsupportedError,
    AIOutcomeUnknownError,
    AIRequestTimeoutError,
)
from app.ai.observability import log_ai_operation_event
from app.ai.usage import AIOperationType, AIUsageMetadata
from app.core.config import Settings

ResponseT = TypeVar("ResponseT", VisionAnalysisResponse, ImageGenerationResponse)


def validate_vision_request_capabilities(
    request: VisionAnalysisRequest,
    *,
    capability: ModelCapabilitySpec,
    settings: Settings,
) -> None:
    """Enforces declared vision model capabilities and size bounds prior to invocation."""
    if not capability.supports_vision_input:
        raise AIModelUnsupportedError(
            message="Selected model does not support vision image analysis.",
            provider=capability.provider,
            model_id=capability.model_id,
        )
    if not capability.supports_structured_output:
        raise AIModelUnsupportedError(
            message="Selected vision model does not support structured JSON output.",
            provider=capability.provider,
            model_id=capability.model_id,
        )
    if request.image.content_type not in capability.supported_input_formats:
        raise AIInvalidInputError(
            message="Input image format is unsupported by selected vision model.",
            provider=capability.provider,
            model_id=capability.model_id,
        )
    effective_max = min(settings.ai_max_input_image_bytes, capability.max_input_image_bytes)
    if request.image.size_bytes > effective_max:
        raise AIInvalidInputError(
            message="Input image exceeds maximum permitted byte size for vision analysis.",
            provider=capability.provider,
            model_id=capability.model_id,
        )
    validate_request_has_no_remote_urls(request.instructions)


def validate_image_request_capabilities(
    request: ImageGenerationRequest,
    *,
    capability: ModelCapabilitySpec,
    settings: Settings,
) -> None:
    """Enforces image generation capabilities strictly rather than silently ignoring unsupported args."""
    if not capability.supports_reference_image_edit:
        raise AIModelUnsupportedError(
            message="Selected model does not support reference-image room editing.",
            provider=capability.provider,
            model_id=capability.model_id,
        )
    if request.reference_image.content_type not in capability.supported_input_formats:
        raise AIInvalidInputError(
            message="Reference image format is unsupported by selected generation model.",
            provider=capability.provider,
            model_id=capability.model_id,
        )
    effective_max = min(settings.ai_max_input_image_bytes, capability.max_input_image_bytes)
    if request.reference_image.size_bytes > effective_max:
        raise AIInvalidInputError(
            message="Reference image exceeds maximum allowed byte size.",
            provider=capability.provider,
            model_id=capability.model_id,
        )
    max_allowed_outputs = min(settings.ai_max_output_images, capability.max_outputs_per_request)
    if request.output_count > max_allowed_outputs:
        raise AIInvalidInputError(
            message=(
                f"Requested output_count={request.output_count} exceeds configured limit "
                f"({max_allowed_outputs})."
            ),
            provider=capability.provider,
            model_id=capability.model_id,
        )
    if request.output_count > 1 and not capability.supports_multiple_outputs:
        raise AIModelUnsupportedError(
            message="Selected model does not support generating multiple outputs per request.",
            provider=capability.provider,
            model_id=capability.model_id,
        )
    if request.output_format not in capability.supported_output_formats:
        raise AIModelUnsupportedError(
            message=f"Requested output format '{request.output_format}' is not supported by this model.",
            provider=capability.provider,
            model_id=capability.model_id,
        )
    if (
        request.aspect_ratio is not None
        and request.aspect_ratio not in capability.supported_aspect_ratios
    ):
        raise AIModelUnsupportedError(
            message=f"Aspect ratio '{request.aspect_ratio}' is not supported by this model.",
            provider=capability.provider,
            model_id=capability.model_id,
        )
    if (
        request.target_resolution is not None
        and request.target_resolution not in capability.supported_resolutions
    ):
        raise AIModelUnsupportedError(
            message=(
                f"Target resolution '{request.target_resolution}' is not supported by this model."
            ),
            provider=capability.provider,
            model_id=capability.model_id,
        )
    if request.mask_image is not None and not capability.supports_mask_editing:
        raise AIModelUnsupportedError(
            message="Mask-based editing is not supported by the selected model.",
            provider=capability.provider,
            model_id=capability.model_id,
        )
    if request.negative_prompt is not None and not capability.supports_negative_prompt:
        raise AIModelUnsupportedError(
            message="Negative prompts are not supported by the selected model.",
            provider=capability.provider,
            model_id=capability.model_id,
        )
    if request.seed is not None and not capability.supports_seed:
        raise AIModelUnsupportedError(
            message="Deterministic seed control is not supported by the selected model.",
            provider=capability.provider,
            model_id=capability.model_id,
        )
    if request.conditioning_strength is not None and not capability.supports_strength:
        raise AIModelUnsupportedError(
            message="Conditioning strength is not supported by the selected model.",
            provider=capability.provider,
            model_id=capability.model_id,
        )
    if (
        request.depth_map_image is not None or request.edge_map_image is not None
    ) and not capability.supports_depth_or_edge_conditioning:
        raise AIModelUnsupportedError(
            message="Depth or edge map conditioning is not supported by the selected model.",
            provider=capability.provider,
            model_id=capability.model_id,
        )
    validate_request_has_no_remote_urls(request.instructions)


class BaseVisionProvider(ABC):
    """Provider-independent asynchronous interface for room photograph understanding."""

    capabilities: ModelCapabilitySpec

    @abstractmethod
    async def analyze_room(
        self,
        request: VisionAnalysisRequest,
    ) -> VisionAnalysisResponse:
        """Executes single-pass vision analysis and returns normalized structured data."""

    async def aclose(self) -> None:
        """Releases any provider transport handles cleanly on app or worker shutdown."""
        return None


class BaseImageGenerationProvider(ABC):
    """Provider-independent asynchronous interface for room interior image transformation."""

    capabilities: ModelCapabilitySpec

    @abstractmethod
    async def generate_design(
        self,
        request: ImageGenerationRequest,
    ) -> ImageGenerationResponse:
        """Generates design transformation artifacts from a validated reference image."""

    async def aclose(self) -> None:
        """Releases any provider transport handles cleanly on app or worker shutdown."""
        return None


async def execute_bounded_ai_operation(
    *,
    settings: Settings,
    operation: AIOperationType,
    capability: ModelCapabilitySpec,
    request_id: str,
    timeout_seconds: float,
    invoke: Callable[[], Awaitable[ResponseT]],
) -> ResponseT:
    """Executes an AI provider operation with kill-switch, timeout, retry safety, and audit logging.

    Retries are forbidden by default (ai_max_retries=0) and NEVER attempted when an error
    indicates an uncertain billable state (timeout or interrupted outbound transport).
    """
    if not settings.ai_enabled:
        raise AIDisabledError()

    if settings.is_production and (
        capability.approval_state == "approved_test_only" or not capability.allow_in_production
    ):
        raise AIModelUnsupportedError(
            message="Test-only AI adapters are disabled in production environments.",
            provider=capability.provider,
            model_id=capability.model_id,
        )

    configured_timeout = (
        settings.resolved_generation_timeout_seconds
        if operation == "image_generation"
        else settings.ai_request_timeout_seconds
    )
    configured_retries = (
        settings.resolved_generation_max_retries
        if operation == "image_generation"
        else settings.ai_max_retries
    )
    effective_timeout = min(timeout_seconds, configured_timeout)
    max_attempts = 1 + configured_retries
    attempt = 0

    while True:
        attempt += 1
        started_ns = time.monotonic_ns()
        try:
            response = await asyncio.wait_for(invoke(), timeout=effective_timeout)
            duration_ms = max(0, (time.monotonic_ns() - started_ns) // 1_000_000)
            usage: AIUsageMetadata = response.usage
            log_ai_operation_event(
                operation=operation,
                provider=capability.provider,
                model_id=capability.model_id,
                request_id=request_id,
                provider_request_id=response.provider_request_id,
                status="succeeded",
                duration_ms=duration_ms,
                usage=usage,
                is_simulated=response.is_simulated,
            )
            return response
        except TimeoutError as exc:
            duration_ms = max(0, (time.monotonic_ns() - started_ns) // 1_000_000)
            timeout_err = AIRequestTimeoutError(
                message="AI provider operation timed out before response completion.",
                outcome_uncertain=True,
                safe_to_auto_retry=False,
                provider=capability.provider,
                model_id=capability.model_id,
            )
            log_ai_operation_event(
                operation=operation,
                provider=capability.provider,
                model_id=capability.model_id,
                request_id=request_id,
                status="failed",
                duration_ms=duration_ms,
                error_code=timeout_err.error_code.value,
                outcome_uncertain=timeout_err.outcome_uncertain,
                is_simulated=capability.approval_state == "approved_test_only",
                level=logging.WARNING,
            )
            raise timeout_err from exc
        except AIError as exc:
            duration_ms = max(0, (time.monotonic_ns() - started_ns) // 1_000_000)
            can_retry = (
                attempt < max_attempts
                and exc.retryable
                and exc.safe_to_auto_retry
                and not exc.outcome_uncertain
            )
            log_ai_operation_event(
                operation=operation,
                provider=capability.provider,
                model_id=capability.model_id,
                request_id=request_id,
                provider_request_id=exc.provider_request_id,
                status="retrying" if can_retry else "failed",
                duration_ms=duration_ms,
                error_code=exc.error_code.value,
                outcome_uncertain=exc.outcome_uncertain,
                is_simulated=capability.approval_state == "approved_test_only",
                level=logging.WARNING if exc.status_code >= 500 or exc.error_code == "AI_RATE_LIMITED" else logging.INFO,
            )
            if not can_retry:
                raise
            delay = min(exc.retry_after_seconds or 0.1, 2.0)
            await asyncio.sleep(delay)
        except Exception as exc:
            # Unexpected unhandled exceptions fail safely as uncertain without exposing raw details.
            duration_ms = max(0, (time.monotonic_ns() - started_ns) // 1_000_000)
            unknown_err = AIOutcomeUnknownError(
                message="Unexpected AI provider adapter failure after dispatch.",
                provider=capability.provider,
                model_id=capability.model_id,
            )
            log_ai_operation_event(
                operation=operation,
                provider=capability.provider,
                model_id=capability.model_id,
                request_id=request_id,
                status="failed",
                duration_ms=duration_ms,
                error_code=unknown_err.error_code.value,
                outcome_uncertain=True,
                is_simulated=capability.approval_state == "approved_test_only",
                level=logging.ERROR,
            )
            raise unknown_err from exc
