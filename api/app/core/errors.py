"""Consistent, sanitized JSON error models and FastAPI exception handlers."""

from http import HTTPStatus
import uuid

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.config import Settings
from app.core.logging import get_logger
from app.middleware.request_id import (
    DEFAULT_REQUEST_ID,
    bind_request_id,
    get_current_request_id,
    reset_request_id,
)

_HTTP_STATUS_CODES: dict[int, str] = {
    400: "bad_request",
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    413: "image_too_large",
    415: "unsupported_media_type",
    422: "validation_error",
    429: "rate_limit_exceeded",
}

_GENERIC_INTERNAL_ERROR_MESSAGE = "An unexpected internal error occurred."


class AppError(Exception):
    """Base application exception mapped deterministically to ErrorResponse."""

    def __init__(
        self,
        *,
        status_code: int,
        code: str,
        message: str,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.headers = headers or {}


class AuthenticationError(AppError):
    """Raised when Bearer credentials are missing, malformed, expired, or invalid (HTTP 401)."""

    def __init__(
        self,
        *,
        code: str = "invalid_access_token",
        message: str = "Invalid authentication credentials.",
    ) -> None:
        super().__init__(
            status_code=status.HTTP_401_UNAUTHORIZED,
            code=code,
            message=message,
            headers={
                "WWW-Authenticate": "Bearer",
                "Cache-Control": "private, no-store",
            },
        )


class AuthorizationForbiddenError(AppError):
    """Raised when an authenticated identity lacks permission for the operation (HTTP 403)."""

    def __init__(
        self,
        *,
        code: str = "access_forbidden",
        message: str = "You do not have permission to perform this action.",
    ) -> None:
        super().__init__(
            status_code=status.HTTP_403_FORBIDDEN,
            code=code,
            message=message,
            headers={"Cache-Control": "private, no-store"},
        )


class AuthServiceUnavailableError(AppError):
    """Raised when authentication configuration or Supabase Auth/JWKS is unavailable (HTTP 503)."""

    def __init__(
        self,
        *,
        message: str = "Authentication verification service is temporarily unavailable.",
    ) -> None:
        super().__init__(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            code="auth_service_unavailable",
            message=message,
            headers={"Cache-Control": "private, no-store"},
        )


class DatabaseServiceUnavailableError(AppError):
    """Raised when user-scoped Supabase database access fails due to service unavailability (HTTP 503)."""

    def __init__(
        self,
        *,
        message: str = "Database service is temporarily unavailable.",
    ) -> None:
        super().__init__(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            code="database_service_unavailable",
            message=message,
            headers={"Cache-Control": "private, no-store"},
        )


class ProjectNotFoundError(AppError):
    """Raised when a project does not exist or is inaccessible to the caller (HTTP 404)."""

    def __init__(
        self,
        *,
        message: str = "Project was not found.",
    ) -> None:
        super().__init__(
            status_code=status.HTTP_404_NOT_FOUND,
            code="project_not_found",
            message=message,
            headers={"Cache-Control": "private, no-store"},
        )


class ProjectStateConflictError(AppError):
    """Raised when a project lifecycle or concurrency state transition is invalid (HTTP 409)."""

    def __init__(
        self,
        *,
        message: str = "Project operation conflicts with the current project state.",
    ) -> None:
        super().__init__(
            status_code=status.HTTP_409_CONFLICT,
            code="project_state_conflict",
            message=message,
            headers={"Cache-Control": "private, no-store"},
        )


class ProjectHasDependenciesError(AppError):
    """Raised when permanent project deletion is blocked by dependent rooms or assets (HTTP 409)."""

    def __init__(
        self,
        *,
        message: str = (
            "Project cannot be permanently deleted while it has associated rooms. "
            "Archive the project instead."
        ),
    ) -> None:
        super().__init__(
            status_code=status.HTTP_409_CONFLICT,
            code="project_has_dependencies",
            message=message,
            headers={"Cache-Control": "private, no-store"},
        )


class InvalidProjectStatusError(AppError):
    """Raised when a project status filter or value fails validation (HTTP 422)."""

    def __init__(
        self,
        *,
        message: str = "Invalid project status value.",
    ) -> None:
        super().__init__(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="invalid_project_status",
            message=message,
            headers={"Cache-Control": "private, no-store"},
        )


class RoomNotFoundError(AppError):
    """Raised when a requested room does not exist or is not visible to the caller (HTTP 404)."""

    def __init__(self, *, message: str = "Room was not found.") -> None:
        super().__init__(
            status_code=status.HTTP_404_NOT_FOUND,
            code="room_not_found",
            message=message,
            headers={"Cache-Control": "private, no-store"},
        )


class RoomHasDependenciesError(AppError):
    """Raised when room deletion is blocked by linked media or dependent assets (HTTP 409)."""

    def __init__(
        self,
        *,
        message: str = (
            "Room cannot be deleted while it has uploaded room photos or associated assets."
        ),
    ) -> None:
        super().__init__(
            status_code=status.HTTP_409_CONFLICT,
            code="room_has_dependencies",
            message=message,
            headers={"Cache-Control": "private, no-store"},
        )


class InvalidRoomTypeError(AppError):
    """Raised when a room type query filter or value fails validation (HTTP 422)."""

    def __init__(self, *, message: str = "Invalid room type value.") -> None:
        super().__init__(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="invalid_room_type",
            message=message,
            headers={"Cache-Control": "private, no-store"},
        )


class InvalidBudgetRangeError(AppError):
    """Raised when merged or submitted room budget bounds violate min/max rules (HTTP 422)."""

    def __init__(
        self,
        *,
        message: str = "budget_max must be greater than or equal to budget_min.",
    ) -> None:
        super().__init__(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="invalid_budget_range",
            message=message,
            headers={"Cache-Control": "private, no-store"},
        )


class InvalidInteriorStyleError(AppError):
    """Raised when a preferred_style_id does not reference an active interior style (HTTP 422)."""

    def __init__(
        self,
        *,
        message: str = "Selected interior style does not exist or is not active.",
    ) -> None:
        super().__init__(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="invalid_interior_style",
            message=message,
            headers={"Cache-Control": "private, no-store"},
        )


class ImageTooLargeError(AppError):
    """Raised when an uploaded room photograph exceeds configured byte limits (HTTP 413)."""

    def __init__(
        self,
        *,
        message: str = "Uploaded photograph exceeds maximum allowed file size.",
    ) -> None:
        super().__init__(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            code="image_too_large",
            message=message,
            headers={"Cache-Control": "private, no-store"},
        )


class UnsupportedImageFormatError(AppError):
    """Raised when decoded image format is unsupported (HTTP 415)."""

    def __init__(
        self,
        *,
        message: str = "Only JPEG, PNG, and WebP photographs are supported.",
    ) -> None:
        super().__init__(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            code="unsupported_image_format",
            message=message,
            headers={"Cache-Control": "private, no-store"},
        )


class InvalidImageContentError(AppError):
    """Raised when uploaded bytes are empty, corrupted, truncated, animated, or unsafe (HTTP 422)."""

    def __init__(
        self,
        *,
        message: str = "Uploaded file is not a valid readable room photograph.",
    ) -> None:
        super().__init__(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="invalid_image_content",
            message=message,
            headers={"Cache-Control": "private, no-store"},
        )


class InvalidImageDimensionsError(AppError):
    """Raised when image dimensions or decoded pixel count violate bounds (HTTP 422)."""

    def __init__(
        self,
        *,
        message: str = "Image dimensions are outside permitted resolution bounds.",
    ) -> None:
        super().__init__(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="invalid_image_dimensions",
            message=message,
            headers={"Cache-Control": "private, no-store"},
        )


class RoomImageNotFoundError(AppError):
    """Raised when a room has no uploaded photograph or the image cannot be found (HTTP 404)."""

    def __init__(
        self,
        *,
        message: str = "Room photograph was not found.",
    ) -> None:
        super().__init__(
            status_code=status.HTTP_404_NOT_FOUND,
            code="room_image_not_found",
            message=message,
            headers={"Cache-Control": "private, no-store"},
        )


class ImageStateConflictError(AppError):
    """Raised when concurrent replacement or removal conflicts with active room state (HTTP 409)."""

    def __init__(
        self,
        *,
        message: str = "Room photograph changed concurrently; retry request.",
    ) -> None:
        super().__init__(
            status_code=status.HTTP_409_CONFLICT,
            code="image_state_conflict",
            message=message,
            headers={"Cache-Control": "private, no-store"},
        )


class ImageUploadFailedError(AppError):
    """Raised when uploading a normalized photograph to private storage fails safely (HTTP 503)."""

    def __init__(
        self,
        *,
        message: str = "Unable to store room photograph right now.",
    ) -> None:
        super().__init__(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            code="image_upload_failed",
            message=message,
            headers={"Cache-Control": "private, no-store"},
        )


class StorageServiceUnavailableError(AppError):
    """Raised when private room storage configuration or connectivity is unavailable (HTTP 503)."""

    def __init__(
        self,
        *,
        message: str = "Room image storage service is temporarily unavailable.",
    ) -> None:
        super().__init__(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            code="storage_service_unavailable",
            message=message,
            headers={"Cache-Control": "private, no-store"},
        )


class JobNotFoundError(AppError):
    """Raised when a requested background job does not exist or is inaccessible (HTTP 404)."""

    def __init__(self, *, message: str = "Background job was not found.") -> None:
        super().__init__(
            status_code=status.HTTP_404_NOT_FOUND,
            code="job_not_found",
            message=message,
            headers={"Cache-Control": "private, no-store"},
        )


class JobStateConflictError(AppError):
    """Raised when a job state transition or cancellation conflicts with active state (HTTP 409)."""

    def __init__(
        self,
        *,
        message: str = "Background job operation conflicts with current job state.",
    ) -> None:
        super().__init__(
            status_code=status.HTTP_409_CONFLICT,
            code="job_state_conflict",
            message=message,
            headers={"Cache-Control": "private, no-store"},
        )


class IdempotencyConflictError(AppError):
    """Raised when an idempotency key is reused with different parameters (HTTP 409)."""

    def __init__(
        self,
        *,
        message: str = "Idempotency key was previously used with different job parameters.",
    ) -> None:
        super().__init__(
            status_code=status.HTTP_409_CONFLICT,
            code="idempotency_conflict",
            message=message,
            headers={"Cache-Control": "private, no-store"},
        )


class UnsupportedJobTypeError(AppError):
    """Raised when an unregistered or disabled background job type is submitted (HTTP 422)."""

    def __init__(self, *, message: str = "Unsupported or unavailable background job type.") -> None:
        super().__init__(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="unsupported_job_type",
            message=message,
            headers={"Cache-Control": "private, no-store"},
        )


class InvalidJobPayloadError(AppError):
    """Raised when submitted background job payload violates size or safety rules (HTTP 422)."""

    def __init__(self, *, message: str = "Background job payload failed validation.") -> None:
        super().__init__(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="invalid_job_payload",
            message=message,
            headers={"Cache-Control": "private, no-store"},
        )


class JobQueueLimitError(AppError):
    """Raised when user pending job quota or Redis queue capacity is exceeded (HTTP 429)."""

    def __init__(
        self,
        *,
        message: str = "Too many pending background jobs; wait for active jobs to finish.",
    ) -> None:
        super().__init__(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            code="job_limit_exceeded",
            message=message,
            headers={"Cache-Control": "private, no-store"},
        )


class QueueServiceUnavailableError(AppError):
    """Raised when Redis queue connectivity or background processing config is unavailable (HTTP 503)."""

    def __init__(
        self,
        *,
        message: str = "Background job queue service is temporarily unavailable.",
    ) -> None:
        super().__init__(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            code="queue_service_unavailable",
            message=message,
            headers={"Cache-Control": "private, no-store"},
        )


class GeneratedDesignNotFoundError(AppError):
    """Raised when a generated design record or private asset does not exist or is inaccessible (HTTP 404)."""

    def __init__(
        self,
        *,
        message: str = "Generated design was not found.",
    ) -> None:
        super().__init__(
            status_code=status.HTTP_404_NOT_FOUND,
            code="generated_design_not_found",
            message=message,
            headers={"Cache-Control": "private, no-store"},
        )


class PersistenceStateConflictError(AppError):
    """Raised when persistence state, storage consistency, or lifecycle transition conflicts (HTTP 409)."""

    def __init__(
        self,
        *,
        message: str = "Design persistence operation conflicts with current lifecycle state.",
    ) -> None:
        super().__init__(
            status_code=status.HTTP_409_CONFLICT,
            code="persistence_state_conflict",
            message=message,
            headers={"Cache-Control": "private, no-store"},
        )


class PersistencePayloadUnsafeError(AppError):
    """Raised when persistence JSON metadata contains forbidden secrets, URLs, or binary data (HTTP 422)."""

    def __init__(
        self,
        *,
        message: str = "Persistence payload contains prohibited secrets, signed URLs, or inline image data.",
    ) -> None:
        super().__init__(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="persistence_payload_unsafe",
            message=message,
            headers={"Cache-Control": "private, no-store"},
        )


class AIDisabledError(AppError):
    """Raised when AI generation workflow or emergency kill-switch disables execution (HTTP 503)."""

    def __init__(
        self,
        *,
        message: str = "AI interior design generation is currently disabled.",
    ) -> None:
        super().__init__(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            code="AI_DISABLED",
            message=message,
            headers={"Cache-Control": "private, no-store"},
        )


class GenerationNotAllowedError(AppError):
    """Raised when caller or project state is not eligible to start AI generation (HTTP 403)."""

    def __init__(
        self,
        *,
        message: str = "AI design generation is not permitted for this room or account.",
    ) -> None:
        super().__init__(
            status_code=status.HTTP_403_FORBIDDEN,
            code="GENERATION_NOT_ALLOWED",
            message=message,
            headers={"Cache-Control": "private, no-store"},
        )


class RoomImageRequiredError(AppError):
    """Raised when a room lacks an uploaded source photograph required for generation (HTTP 422)."""

    def __init__(
        self,
        *,
        message: str = "Upload a room photograph before requesting AI design generation.",
    ) -> None:
        super().__init__(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="ROOM_IMAGE_REQUIRED",
            message=message,
            headers={"Cache-Control": "private, no-store"},
        )


class SourceImageChangedError(AppError):
    """Raised when source photograph revision changed or was removed concurrently (HTTP 409)."""

    def __init__(
        self,
        *,
        message: str = "The source room photograph changed; refresh and resubmit your request.",
    ) -> None:
        super().__init__(
            status_code=status.HTTP_409_CONFLICT,
            code="SOURCE_IMAGE_CHANGED",
            message=message,
            headers={"Cache-Control": "private, no-store"},
        )


class ConsentRequiredError(AppError):
    """Raised when explicit AI image processing consent is missing or outdated (HTTP 403)."""

    def __init__(
        self,
        *,
        message: str = "Explicit AI photograph processing consent is required before generation.",
    ) -> None:
        super().__init__(
            status_code=status.HTTP_403_FORBIDDEN,
            code="CONSENT_REQUIRED",
            message=message,
            headers={"Cache-Control": "private, no-store"},
        )


class DesignPreferenceConflictError(AppError):
    """Raised when design preferences contain unresolved blocking conflicts (HTTP 422)."""

    def __init__(
        self,
        *,
        message: str = "Selected design preferences conflict with room preservation or safety rules.",
    ) -> None:
        super().__init__(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code="DESIGN_PREFERENCE_CONFLICT",
            message=message,
            headers={"Cache-Control": "private, no-store"},
        )


class GenerationLimitReachedError(AppError):
    """Raised when per-user concurrent generation limit is reached (HTTP 429)."""

    def __init__(
        self,
        *,
        message: str = "Concurrent AI generation limit reached; wait for active generations to finish.",
    ) -> None:
        super().__init__(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            code="GENERATION_LIMIT_REACHED",
            message=message,
            headers={"Cache-Control": "private, no-store", "Retry-After": "10"},
        )


class AIBudgetExceededError(AppError):
    """Raised when durable spending ceiling or operation authorization is absent or exhausted (HTTP 429)."""

    def __init__(
        self,
        *,
        message: str = "AI generation spending authorization is unavailable or exhausted.",
    ) -> None:
        super().__init__(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            code="AI_BUDGET_EXCEEDED",
            message=message,
            headers={"Cache-Control": "private, no-store"},
        )


class GenerationNotFoundError(AppError):
    """Raised when a generation record does not exist or belongs to another user (HTTP 404)."""

    def __init__(
        self,
        *,
        message: str = "Design generation request was not found.",
    ) -> None:
        super().__init__(
            status_code=status.HTTP_404_NOT_FOUND,
            code="generation_not_found",
            message=message,
            headers={"Cache-Control": "private, no-store"},
        )


class GenerationIdempotencyConflictError(AppError):
    """Raised when an Idempotency-Key is reused with differing parameters (HTTP 409)."""

    def __init__(
        self,
        *,
        message: str = "Idempotency-Key was previously used with different generation parameters.",
    ) -> None:
        super().__init__(
            status_code=status.HTTP_409_CONFLICT,
            code="IDEMPOTENCY_CONFLICT",
            message=message,
            headers={"Cache-Control": "private, no-store"},
        )


class AIQuotaExceededError(AppError):
    """Raised when daily/monthly generation quota is exhausted (HTTP 429)."""

    def __init__(
        self,
        *,
        message: str = "Your AI generation quota for the current period has been reached.",
        retry_after_seconds: int | None = None,
    ) -> None:
        headers = {"Cache-Control": "private, no-store"}
        if retry_after_seconds is not None and retry_after_seconds > 0:
            headers["Retry-After"] = str(retry_after_seconds)
        super().__init__(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            code="AI_QUOTA_EXCEEDED",
            message=message,
            headers=headers,
        )


class AICreditsInsufficientError(AppError):
    """Raised when internal non-monetary generation credits are insufficient (HTTP 403)."""

    def __init__(
        self,
        *,
        message: str = "Insufficient generation credits available for this request.",
    ) -> None:
        super().__init__(
            status_code=status.HTTP_403_FORBIDDEN,
            code="AI_CREDITS_INSUFFICIENT",
            message=message,
            headers={"Cache-Control": "private, no-store"},
        )


class AIConcurrencyLimitError(AppError):
    """Raised when concurrent or pending group limit is reached (HTTP 429)."""

    def __init__(
        self,
        *,
        message: str = "Active generation concurrency limit reached; wait for current requests to finish.",
    ) -> None:
        super().__init__(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            code="AI_CONCURRENCY_LIMIT",
            message=message,
            headers={"Cache-Control": "private, no-store", "Retry-After": "10"},
        )


class AIRateLimitedHttpError(AppError):
    """Raised when a layered transient rate limit is exceeded (HTTP 429)."""

    def __init__(
        self,
        *,
        message: str = "Too many requests; please wait briefly before trying again.",
        retry_after_seconds: int = 10,
    ) -> None:
        super().__init__(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            code="AI_RATE_LIMITED",
            message=message,
            headers={
                "Cache-Control": "private, no-store",
                "Retry-After": str(max(1, retry_after_seconds)),
            },
        )


class AIPricingUnavailableError(AppError):
    """Raised when verified provider pricing is unavailable for a billable operation (HTTP 503)."""

    def __init__(
        self,
        *,
        message: str = "Verified pricing configuration is unavailable; billable execution is paused.",
    ) -> None:
        super().__init__(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            code="AI_PRICING_UNAVAILABLE",
            message=message,
            headers={"Cache-Control": "private, no-store"},
        )


class AISpendingAuthorizationFailedError(AppError):
    """Raised when durable spending authorization fails closed (HTTP 403)."""

    def __init__(
        self,
        *,
        message: str = "Durable spending authorization failed for this request.",
    ) -> None:
        super().__init__(
            status_code=status.HTTP_403_FORBIDDEN,
            code="AI_SPENDING_AUTHORIZATION_FAILED",
            message=message,
            headers={"Cache-Control": "private, no-store"},
        )


class AIReconciliationRequiredError(AppError):
    """Raised when unresolved billable liability blocks further spending (HTTP 409)."""

    def __init__(
        self,
        *,
        message: str = "An unresolved AI operation requires reconciliation before proceeding.",
    ) -> None:
        super().__init__(
            status_code=status.HTTP_409_CONFLICT,
            code="AI_RECONCILIATION_REQUIRED",
            message=message,
            headers={"Cache-Control": "private, no-store"},
        )


class AdminAuthorizationNotConfiguredError(AppError):
    """Raised fail-closed because no verified server-side admin RBAC system exists yet (HTTP 403)."""

    def __init__(
        self,
        *,
        message: str = "Administrative authorization is not enabled in this environment.",
    ) -> None:
        super().__init__(
            status_code=status.HTTP_403_FORBIDDEN,
            code="ADMIN_AUTHORIZATION_NOT_CONFIGURED",
            message=message,
            headers={"Cache-Control": "private, no-store"},
        )


class AdminPermissionDeniedError(AppError):
    """Raised when an authenticated account lacks the required admin permission (HTTP 403)."""

    def __init__(
        self,
        *,
        message: str = "You do not have permission to perform this administrative action.",
    ) -> None:
        super().__init__(
            status_code=status.HTTP_403_FORBIDDEN,
            code="ADMIN_PERMISSION_DENIED",
            message=message,
            headers={"Cache-Control": "private, no-store"},
        )


class AdminStepUpRequiredError(AppError):
    """Raised when MFA (aal2) or recent authentication is required for a sensitive op (HTTP 403)."""

    def __init__(
        self,
        *,
        message: str = "Multi-factor or recent authentication is required for this sensitive operation.",
    ) -> None:
        super().__init__(
            status_code=status.HTTP_403_FORBIDDEN,
            code="ADMIN_STEP_UP_REQUIRED",
            message=message,
            headers={"Cache-Control": "private, no-store"},
        )


class AdminEmailVerificationRequiredError(AppError):
    """Raised when an unverified email account attempts administrative access (HTTP 403)."""

    def __init__(
        self,
        *,
        message: str = "A verified email address is required for administrative access.",
    ) -> None:
        super().__init__(
            status_code=status.HTTP_403_FORBIDDEN,
            code="ADMIN_EMAIL_NOT_VERIFIED",
            message=message,
            headers={"Cache-Control": "private, no-store"},
        )


class AdminPrivilegeEscalationError(AppError):
    """Raised when self-assignment or upward permission escalation is attempted (HTTP 403)."""

    def __init__(
        self,
        *,
        message: str = "This administrative role change exceeds permitted authorization boundaries.",
    ) -> None:
        super().__init__(
            status_code=status.HTTP_403_FORBIDDEN,
            code="ADMIN_PRIVILEGE_ESCALATION_BLOCKED",
            message=message,
            headers={"Cache-Control": "private, no-store"},
        )


class LastSuperAdminProtectedError(AppError):
    """Raised when revoking an assignment would remove the final active SUPER_ADMIN (HTTP 409)."""

    def __init__(
        self,
        *,
        message: str = "The final active Super Administrator cannot be revoked.",
    ) -> None:
        super().__init__(
            status_code=status.HTTP_409_CONFLICT,
            code="LAST_SUPER_ADMIN_PROTECTED",
            message=message,
            headers={"Cache-Control": "private, no-store"},
        )


class AdminAuthorizationUnavailableError(AppError):
    """Raised fail-closed when authoritative RBAC storage cannot be reached (HTTP 503)."""

    def __init__(
        self,
        *,
        message: str = "Administrative authorization service is temporarily unavailable.",
    ) -> None:
        super().__init__(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            code="ADMIN_AUTHORIZATION_UNAVAILABLE",
            message=message,
            headers={"Cache-Control": "private, no-store"},
        )


class ValidationIssue(BaseModel):
    """Safe validation error item omitting submitted raw input values."""

    model_config = ConfigDict(frozen=True)

    field: str
    message: str
    type: str


class ErrorBody(BaseModel):
    """Consistent error envelope payload returned across API failures."""

    model_config = ConfigDict(frozen=True)

    code: str
    message: str
    request_id: str
    details: list[ValidationIssue] | None = None


class ErrorResponse(BaseModel):
    """Top-level JSON response wrapper for API errors."""

    model_config = ConfigDict(frozen=True)

    error: ErrorBody


def _resolve_request_id(request: Request) -> str:
    """Retrieves the request correlation ID from request state, context, or fresh fallback."""
    state_id = getattr(request.state, "request_id", None)
    if isinstance(state_id, str) and state_id and state_id != DEFAULT_REQUEST_ID:
        return state_id

    ctx_id = get_current_request_id()
    if ctx_id and ctx_id != DEFAULT_REQUEST_ID:
        return ctx_id

    return uuid.uuid4().hex


def _resolve_error_code(status_code: int) -> str:
    if status_code in _HTTP_STATUS_CODES:
        return _HTTP_STATUS_CODES[status_code]
    if status_code >= 500:
        return "internal_server_error"
    return "client_error"


def _resolve_http_message(exc: StarletteHTTPException) -> str:
    if exc.status_code >= 500:
        return _GENERIC_INTERNAL_ERROR_MESSAGE
    if isinstance(exc.detail, str) and exc.detail.strip():
        return exc.detail.strip()
    try:
        return HTTPStatus(exc.status_code).phrase
    except ValueError:
        return "Request could not be completed."


def _build_error_payload(
    *,
    code: str,
    message: str,
    request_id: str,
    details: list[ValidationIssue] | None = None,
) -> dict[str, object]:
    model = ErrorResponse(
        error=ErrorBody(
            code=code,
            message=message,
            request_id=request_id,
            details=details,
        )
    )
    return model.model_dump(exclude_none=True)


def register_exception_handlers(app: FastAPI, settings: Settings) -> None:
    """Registers unified, secret-safe exception handlers for app, HTTP, validation, and 500 errors."""
    logger = get_logger()

    @app.exception_handler(AppError)
    async def handle_app_error(
        request: Request,
        exc: AppError,
    ) -> JSONResponse:
        request_id = _resolve_request_id(request)
        if exc.status_code >= 500:
            logger.error(
                "AppError %s (%s) on %s %s",
                exc.status_code,
                exc.code,
                request.method,
                request.url.path,
            )
        else:
            logger.info(
                "AppError %s (%s) on %s %s",
                exc.status_code,
                exc.code,
                request.method,
                request.url.path,
            )

        headers = dict(exc.headers)
        headers.setdefault("X-Request-ID", request_id)
        return JSONResponse(
            status_code=exc.status_code,
            content=_build_error_payload(
                code=exc.code,
                message=exc.message,
                request_id=request_id,
            ),
            headers=headers,
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_exception(
        request: Request,
        exc: StarletteHTTPException,
    ) -> JSONResponse:
        request_id = _resolve_request_id(request)
        code = _resolve_error_code(exc.status_code)
        message = _resolve_http_message(exc)
        if exc.status_code >= 500:
            logger.error(
                "HTTP %s raised for %s %s",
                exc.status_code,
                request.method,
                request.url.path,
            )
        else:
            logger.info(
                "HTTP %s (%s) on %s %s",
                exc.status_code,
                code,
                request.method,
                request.url.path,
            )

        headers = dict(exc.headers) if exc.headers else {}
        headers.setdefault("X-Request-ID", request_id)
        return JSONResponse(
            status_code=exc.status_code,
            content=_build_error_payload(
                code=code,
                message=message,
                request_id=request_id,
            ),
            headers=headers,
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_exception(
        request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        request_id = _resolve_request_id(request)
        issues = [
            ValidationIssue(
                field=".".join(str(part) for part in err.get("loc", ())) or "request",
                message=str(err.get("msg", "Invalid request input.")),
                type=str(err.get("type", "value_error")),
            )
            for err in exc.errors()
        ]
        logger.info(
            "Validation error (%d issue(s)) on %s %s",
            len(issues),
            request.method,
            request.url.path,
        )
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content=_build_error_payload(
                code="validation_error",
                message="Request validation failed.",
                request_id=request_id,
                details=issues,
            ),
            headers={"X-Request-ID": request_id},
        )

    @app.exception_handler(Exception)
    async def handle_unhandled_exception(
        request: Request,
        exc: Exception,
    ) -> JSONResponse:
        request_id = _resolve_request_id(request)
        token = bind_request_id(request_id)
        try:
            # Never log raw request bodies, auth headers, or unvalidated exception strings.
            logger.error(
                "Unhandled exception (%s) on %s %s",
                type(exc).__name__,
                request.method,
                request.url.path,
            )
        finally:
            reset_request_id(token)

        headers: dict[str, str] = {"X-Request-ID": request_id}
        origin = request.headers.get("origin")
        if origin and origin in settings.cors_allowed_origins:
            headers["Access-Control-Allow-Origin"] = origin
            headers["Vary"] = "Origin"

        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=_build_error_payload(
                code="internal_server_error",
                message=_GENERIC_INTERNAL_ERROR_MESSAGE,
                request_id=request_id,
            ),
            headers=headers,
        )
