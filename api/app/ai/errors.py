"""Normalized AI error classification and safe transport error mapping."""

from __future__ import annotations

from enum import StrEnum
import re
from typing import Any, Literal

from fastapi import status
import httpx

from app.core.errors import AppError

AIErrorCategory = Literal[
    "configuration",
    "input",
    "transient_infrastructure",
    "rate_limit",
    "safety_rejection",
    "response_validation",
    "quota_or_budget",
    "uncertain_outcome",
]

_SECRET_PATTERN = re.compile(
    r"(?:Bearer\s+[A-Za-z0-9._~+/-]+=*|sk-[A-Za-z0-9_-]{8,}|AIza[0-9A-Za-z_-]{12,})",
    flags=re.IGNORECASE,
)


def sanitize_ai_error_detail(message: str | None) -> str:
    """Scrubs potential secret tokens or line breaks before emitting internal AI messages."""
    if not message:
        return "AI service request failed."
    single_line = " ".join(message.replace("\x00", "").split())
    return _SECRET_PATTERN.sub("[REDACTED]", single_line)[:300]


class AIErrorCode(StrEnum):
    """Canonical normalized internal AI error identifiers."""

    AI_DISABLED = "AI_DISABLED"
    AI_CONFIGURATION_INVALID = "AI_CONFIGURATION_INVALID"
    AI_PROVIDER_UNAVAILABLE = "AI_PROVIDER_UNAVAILABLE"
    AI_AUTHENTICATION_FAILED = "AI_AUTHENTICATION_FAILED"
    AI_MODEL_UNSUPPORTED = "AI_MODEL_UNSUPPORTED"
    AI_INVALID_INPUT = "AI_INVALID_INPUT"
    AI_RATE_LIMITED = "AI_RATE_LIMITED"
    AI_REQUEST_TIMEOUT = "AI_REQUEST_TIMEOUT"
    AI_CONTENT_REJECTED = "AI_CONTENT_REJECTED"
    AI_INVALID_RESPONSE = "AI_INVALID_RESPONSE"
    AI_QUOTA_EXCEEDED = "AI_QUOTA_EXCEEDED"
    AI_BUDGET_EXCEEDED = "AI_BUDGET_EXCEEDED"
    AI_OUTCOME_UNKNOWN = "AI_OUTCOME_UNKNOWN"


class AIError(AppError):
    """Base application exception for all provider-independent and adapter AI errors."""

    def __init__(
        self,
        *,
        status_code: int,
        error_code: AIErrorCode,
        category: AIErrorCategory,
        message: str,
        retryable: bool = False,
        safe_to_auto_retry: bool = False,
        outcome_uncertain: bool = False,
        provider: str | None = None,
        model_id: str | None = None,
        provider_request_id: str | None = None,
        retry_after_seconds: float | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        merged_headers = {"Cache-Control": "private, no-store"}
        if headers:
            merged_headers.update(headers)
        super().__init__(
            status_code=status_code,
            code=error_code.value.lower(),
            message=sanitize_ai_error_detail(message),
            headers=merged_headers,
        )
        self.error_code = error_code
        self.category = category
        self.retryable = retryable
        # Auto-retry is forbidden whenever outcome may have already triggered provider billing.
        self.safe_to_auto_retry = bool(retryable and safe_to_auto_retry and not outcome_uncertain)
        self.outcome_uncertain = outcome_uncertain
        self.provider = provider
        self.model_id = model_id
        self.provider_request_id = provider_request_id
        self.retry_after_seconds = retry_after_seconds


class AIDisabledError(AIError):
    """Raised whenever AI operations are invoked while AI_ENABLED is false."""

    def __init__(self, *, message: str = "AI processing is currently disabled.") -> None:
        super().__init__(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            error_code=AIErrorCode.AI_DISABLED,
            category="configuration",
            message=message,
        )


class AIConfigurationInvalidError(AIError):
    """Raised when provider selection, credentials, or approval prerequisites are invalid."""

    def __init__(
        self,
        *,
        message: str = "AI provider configuration is incomplete or unapproved.",
        provider: str | None = None,
        model_id: str | None = None,
    ) -> None:
        super().__init__(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            error_code=AIErrorCode.AI_CONFIGURATION_INVALID,
            category="configuration",
            message=message,
            provider=provider,
            model_id=model_id,
        )


class AIProviderUnavailableError(AIError):
    """Raised when an approved AI provider suffers a transient connectivity or 5xx error."""

    def __init__(
        self,
        *,
        message: str = "AI provider is temporarily unavailable.",
        safe_to_auto_retry: bool = False,
        outcome_uncertain: bool = False,
        provider: str | None = None,
        model_id: str | None = None,
        provider_request_id: str | None = None,
    ) -> None:
        super().__init__(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            error_code=AIErrorCode.AI_PROVIDER_UNAVAILABLE,
            category="transient_infrastructure",
            message=message,
            retryable=True,
            safe_to_auto_retry=safe_to_auto_retry,
            outcome_uncertain=outcome_uncertain,
            provider=provider,
            model_id=model_id,
            provider_request_id=provider_request_id,
        )


class AIAuthenticationFailedError(AIError):
    """Raised on upstream AI provider 401/403 authentication or authorization failures."""

    def __init__(
        self,
        *,
        message: str = "Upstream AI provider authentication failed.",
        provider: str | None = None,
        model_id: str | None = None,
        provider_request_id: str | None = None,
    ) -> None:
        super().__init__(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            error_code=AIErrorCode.AI_AUTHENTICATION_FAILED,
            category="configuration",
            message=message,
            provider=provider,
            model_id=model_id,
            provider_request_id=provider_request_id,
        )


class AIModelUnsupportedError(AIError):
    """Raised when a provider/model lacks an active capability or requests unsupported options."""

    def __init__(
        self,
        *,
        message: str = "Requested AI model or option is unsupported.",
        provider: str | None = None,
        model_id: str | None = None,
    ) -> None:
        super().__init__(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            error_code=AIErrorCode.AI_MODEL_UNSUPPORTED,
            category="configuration",
            message=message,
            provider=provider,
            model_id=model_id,
        )


class AIInvalidInputError(AIError):
    """Raised when image bytes, dimensions, instructions, or request parameters fail validation."""

    def __init__(
        self,
        *,
        message: str = "Input data rejected by AI request validation.",
        provider: str | None = None,
        model_id: str | None = None,
    ) -> None:
        super().__init__(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            error_code=AIErrorCode.AI_INVALID_INPUT,
            category="input",
            message=message,
            provider=provider,
            model_id=model_id,
        )


class AIRateLimitedError(AIError):
    """Raised when upstream AI provider throttles traffic with HTTP 429."""

    def __init__(
        self,
        *,
        message: str = "AI provider rate limit reached. Please retry shortly.",
        safe_to_auto_retry: bool = True,
        retry_after_seconds: float | None = None,
        provider: str | None = None,
        model_id: str | None = None,
        provider_request_id: str | None = None,
    ) -> None:
        headers = (
            {"Retry-After": str(max(1, int(round(retry_after_seconds))))}
            if retry_after_seconds is not None and retry_after_seconds > 0
            else None
        )
        super().__init__(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            error_code=AIErrorCode.AI_RATE_LIMITED,
            category="rate_limit",
            message=message,
            retryable=True,
            safe_to_auto_retry=safe_to_auto_retry,
            provider=provider,
            model_id=model_id,
            provider_request_id=provider_request_id,
            retry_after_seconds=retry_after_seconds,
            headers=headers,
        )


class AIRequestTimeoutError(AIError):
    """Raised when AI request execution exceeds configured timeout limits.

    By default timeouts after outbound dispatch are marked uncertain so potentially
    billable requests are never blindly duplicated by retry loops.
    """

    def __init__(
        self,
        *,
        message: str = "AI provider request timed out before confirmation.",
        outcome_uncertain: bool = True,
        safe_to_auto_retry: bool = False,
        provider: str | None = None,
        model_id: str | None = None,
        provider_request_id: str | None = None,
    ) -> None:
        super().__init__(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            error_code=AIErrorCode.AI_REQUEST_TIMEOUT,
            category="uncertain_outcome" if outcome_uncertain else "transient_infrastructure",
            message=message,
            retryable=not outcome_uncertain,
            safe_to_auto_retry=safe_to_auto_retry and not outcome_uncertain,
            outcome_uncertain=outcome_uncertain,
            provider=provider,
            model_id=model_id,
            provider_request_id=provider_request_id,
        )


class AIContentRejectedError(AIError):
    """Raised when provider content moderation or safety checks block input or output."""

    def __init__(
        self,
        *,
        message: str = "Design request could not be completed due to safety policy restrictions.",
        provider: str | None = None,
        model_id: str | None = None,
        provider_request_id: str | None = None,
    ) -> None:
        super().__init__(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            error_code=AIErrorCode.AI_CONTENT_REJECTED,
            category="safety_rejection",
            message=message,
            provider=provider,
            model_id=model_id,
            provider_request_id=provider_request_id,
        )


class AIInvalidResponseError(AIError):
    """Raised when provider output fails JSON schema, MIME, or Pillow pixel validation."""

    def __init__(
        self,
        *,
        message: str = "AI provider returned an invalid or unreadable response.",
        provider: str | None = None,
        model_id: str | None = None,
        provider_request_id: str | None = None,
    ) -> None:
        super().__init__(
            status_code=status.HTTP_502_BAD_GATEWAY,
            error_code=AIErrorCode.AI_INVALID_RESPONSE,
            category="response_validation",
            message=message,
            provider=provider,
            model_id=model_id,
            provider_request_id=provider_request_id,
        )


class AIQuotaExceededError(AIError):
    """Raised when upstream provider or internal application request quotas are exhausted."""

    def __init__(
        self,
        *,
        message: str = "AI request quota has been exceeded.",
        provider: str | None = None,
        model_id: str | None = None,
    ) -> None:
        super().__init__(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            error_code=AIErrorCode.AI_QUOTA_EXCEEDED,
            category="quota_or_budget",
            message=message,
            provider=provider,
            model_id=model_id,
        )


class AIBudgetExceededError(AIError):
    """Raised when spending caps block additional potentially billable AI requests."""

    def __init__(
        self,
        *,
        message: str = "Configured AI spending budget guard prevented this request.",
        provider: str | None = None,
        model_id: str | None = None,
    ) -> None:
        super().__init__(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            error_code=AIErrorCode.AI_BUDGET_EXCEEDED,
            category="quota_or_budget",
            message=message,
            provider=provider,
            model_id=model_id,
        )


class AIOutcomeUnknownError(AIError):
    """Raised when an operation fails after dispatch such that provider billing state is uncertain."""

    def __init__(
        self,
        *,
        message: str = "AI request outcome is uncertain after dispatch; automatic duplicate retry blocked.",
        provider: str | None = None,
        model_id: str | None = None,
        provider_request_id: str | None = None,
    ) -> None:
        super().__init__(
            status_code=status.HTTP_502_BAD_GATEWAY,
            error_code=AIErrorCode.AI_OUTCOME_UNKNOWN,
            category="uncertain_outcome",
            message=message,
            retryable=False,
            safe_to_auto_retry=False,
            outcome_uncertain=True,
            provider=provider,
            model_id=model_id,
            provider_request_id=provider_request_id,
        )


def parse_retry_after_header(raw_value: str | None, *, max_seconds: float = 60.0) -> float | None:
    """Parses numeric HTTP Retry-After header values safely within bounded limits."""
    if not raw_value:
        return None
    try:
        parsed = float(raw_value.strip())
    except ValueError:
        return None
    if parsed <= 0:
        return None
    return min(parsed, max_seconds)


def classify_http_transport_error(
    exc: Exception,
    *,
    provider: str,
    model_id: str,
    request_dispatched: bool = True,
) -> AIError:
    """Maps low-level HTTPX transport exceptions safely to normalized AIError subclasses."""
    if isinstance(exc, AIError):
        return exc
    if isinstance(exc, httpx.ConnectTimeout | httpx.ConnectError):
        return AIProviderUnavailableError(
            message="Could not establish connection to AI provider.",
            safe_to_auto_retry=True,
            outcome_uncertain=False,
            provider=provider,
            model_id=model_id,
        )
    if isinstance(exc, httpx.TimeoutException):
        return AIRequestTimeoutError(
            message="AI provider request timed out waiting for response.",
            outcome_uncertain=request_dispatched,
            safe_to_auto_retry=not request_dispatched,
            provider=provider,
            model_id=model_id,
        )
    if isinstance(exc, httpx.TransportError):
        if request_dispatched:
            return AIOutcomeUnknownError(
                message="Transport connection interrupted after request dispatch.",
                provider=provider,
                model_id=model_id,
            )
        return AIProviderUnavailableError(
            message="Transport error before AI request dispatch.",
            safe_to_auto_retry=True,
            outcome_uncertain=False,
            provider=provider,
            model_id=model_id,
        )
    return AIProviderUnavailableError(
        message="Unexpected AI transport failure.",
        safe_to_auto_retry=False,
        outcome_uncertain=request_dispatched,
        provider=provider,
        model_id=model_id,
    )


def classify_http_status_error(
    status_code: int,
    *,
    provider: str,
    model_id: str,
    provider_request_id: str | None = None,
    retry_after_seconds: float | None = None,
    error_context: dict[str, Any] | None = None,
) -> AIError:
    """Maps documented HTTP response status codes to non-leaking normalized AIError types."""
    del error_context  # Kept intentionally unused on response messages so raw provider text never leaks.
    if status_code in (401, 403):
        return AIAuthenticationFailedError(
            provider=provider,
            model_id=model_id,
            provider_request_id=provider_request_id,
        )
    if status_code == 429:
        return AIRateLimitedError(
            retry_after_seconds=retry_after_seconds,
            provider=provider,
            model_id=model_id,
            provider_request_id=provider_request_id,
        )
    if status_code == 408 or status_code == 504:
        return AIRequestTimeoutError(
            outcome_uncertain=True,
            safe_to_auto_retry=False,
            provider=provider,
            model_id=model_id,
            provider_request_id=provider_request_id,
        )
    if status_code in (400, 413, 415, 422):
        return AIInvalidInputError(
            message="AI provider rejected the request parameters or image input.",
            provider=provider,
            model_id=model_id,
        )
    if status_code == 404:
        return AIModelUnsupportedError(
            message="Configured AI model endpoint was not found by the provider.",
            provider=provider,
            model_id=model_id,
        )
    if status_code in (500, 502, 503):
        return AIProviderUnavailableError(
            message=f"AI provider returned temporary server status {status_code}.",
            safe_to_auto_retry=False,
            outcome_uncertain=True,
            provider=provider,
            model_id=model_id,
            provider_request_id=provider_request_id,
        )
    return AIOutcomeUnknownError(
        message=f"Unexpected AI provider HTTP status {status_code}.",
        provider=provider,
        model_id=model_id,
        provider_request_id=provider_request_id,
    )
