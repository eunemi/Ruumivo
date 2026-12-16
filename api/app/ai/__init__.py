"""Provider-independent AI integration foundation for Ruumivo."""

from app.ai.capabilities import (
    CapabilityRegistry,
    ModelCapabilitySpec,
    create_default_capability_registry,
)
from app.ai.contracts import (
    GeneratedImageArtifact,
    ImageGenerationRequest,
    ImageGenerationResponse,
    TrustedImageInput,
    VisionAnalysisRequest,
    VisionAnalysisResponse,
    parse_untrusted_structured_json,
)
from app.ai.errors import (
    AIAuthenticationFailedError,
    AIBudgetExceededError,
    AIConfigurationInvalidError,
    AIContentRejectedError,
    AIDisabledError,
    AIError,
    AIErrorCode,
    AIInvalidInputError,
    AIInvalidResponseError,
    AIModelUnsupportedError,
    AIOutcomeUnknownError,
    AIProviderUnavailableError,
    AIQuotaExceededError,
    AIRateLimitedError,
    AIRequestTimeoutError,
)
from app.ai.media import (
    fetch_verified_remote_image,
    validate_generated_image_output,
    validate_remote_output_url,
    validate_trusted_input_image,
)
from app.ai.providers.base import (
    BaseImageGenerationProvider,
    BaseVisionProvider,
)
from app.ai.registry import AIProviderRegistry
from app.ai.usage import AIUsageMetadata, build_usage_metadata

__all__ = [
    "AIAuthenticationFailedError",
    "AIBudgetExceededError",
    "AIConfigurationInvalidError",
    "AIContentRejectedError",
    "AIDisabledError",
    "AIError",
    "AIErrorCode",
    "AIInvalidInputError",
    "AIInvalidResponseError",
    "AIModelUnsupportedError",
    "AIOutcomeUnknownError",
    "AIProviderRegistry",
    "AIProviderUnavailableError",
    "AIQuotaExceededError",
    "AIRateLimitedError",
    "AIRequestTimeoutError",
    "AIUsageMetadata",
    "BaseImageGenerationProvider",
    "BaseVisionProvider",
    "CapabilityRegistry",
    "GeneratedImageArtifact",
    "ImageGenerationRequest",
    "ImageGenerationResponse",
    "ModelCapabilitySpec",
    "TrustedImageInput",
    "VisionAnalysisRequest",
    "VisionAnalysisResponse",
    "build_usage_metadata",
    "create_default_capability_registry",
    "fetch_verified_remote_image",
    "parse_untrusted_structured_json",
    "validate_generated_image_output",
    "validate_remote_output_url",
    "validate_trusted_input_image",
]
