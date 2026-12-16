"""Sanitized structured logging for AI operations (never emits credentials, images, or prompts)."""

from __future__ import annotations

import logging

from app.ai.usage import AIOperationType, AIUsageMetadata
from app.core.logging import get_logger

_logger = get_logger("ruumivo.api.ai")


def log_ai_operation_event(
    *,
    operation: AIOperationType,
    provider: str,
    model_id: str,
    request_id: str,
    status: str,
    duration_ms: int,
    provider_request_id: str | None = None,
    error_code: str | None = None,
    outcome_uncertain: bool | None = None,
    usage: AIUsageMetadata | None = None,
    is_simulated: bool = False,
    level: int = logging.INFO,
) -> None:
    """Emits a sanitized single-line audit record containing only safe operational metadata.

    Intentionally excludes API keys, Authorization headers, raw images, signed URLs,
    prompts, user notes, and generated model content.
    """
    usage_status = usage.usage_status if usage is not None else "unknown"
    in_tok = usage.input_tokens if usage is not None else None
    out_tok = usage.output_tokens if usage is not None else None
    img_cnt = usage.image_count if usage is not None else None

    _logger.log(
        level,
        "ai_operation operation=%s provider=%s model=%s ai_request_id=%s "
        "provider_request_id=%s status=%s duration_ms=%d error_code=%s "
        "outcome_uncertain=%s usage_status=%s input_tokens=%s output_tokens=%s "
        "image_count=%s simulated=%s",
        operation,
        provider,
        model_id,
        request_id,
        provider_request_id or "-",
        status,
        max(0, int(duration_ms)),
        error_code or "-",
        "-" if outcome_uncertain is None else str(outcome_uncertain).lower(),
        usage_status,
        "-" if in_tok is None else str(in_tok),
        "-" if out_tok is None else str(out_tok),
        "-" if img_cnt is None else str(img_cnt),
        str(is_simulated).lower(),
    )
