"""Prompt length bounds, mandatory constraint retention verification, and reproducibility hashing."""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from app.ai.errors import AIInvalidInputError
from app.ai.prompt_engine.schemas import DesignPlan

DEFAULT_MAX_PROMPT_CHARS = 6000

_LEAKED_CREDENTIAL_OR_URL_RE = re.compile(
    r"(?:Bearer\s+[A-Za-z0-9._~+/-]+=*|\bsk-(?:proj-|live-|test-)?[A-Za-z0-9]{16,}|\bAIza[0-9A-Za-z_-]{12,}|"
    r"\bsb_secret_[A-Za-z0-9_-]{6,}|supabase\.co/storage/v1/object/sign|token=[A-Za-z0-9._-]+)",
    flags=re.IGNORECASE,
)


def strip_untrusted_notes_block(rendered_prompt: str) -> tuple[str, bool]:
    """Deterministically removes optional trailing untrusted notes block when compacting."""
    marker = "[UNTRUSTED_USER_STYLE_CONTEXT"
    idx = rendered_prompt.find(marker)
    if idx == -1:
        return rendered_prompt, False
    return rendered_prompt[:idx].rstrip(), True


def validate_rendered_prompt_invariants(
    *,
    generation_instructions: str,
    negative_prompt: str | None,
    plan: DesignPlan,
    max_prompt_chars: int = DEFAULT_MAX_PROMPT_CHARS,
) -> None:
    """Enforces length ceiling, zero credential/URL leakage, and mandatory rule retention."""
    if not generation_instructions.strip():
        raise AIInvalidInputError(message="Rendered generation instructions cannot be empty.")

    if len(generation_instructions) > max_prompt_chars:
        raise AIInvalidInputError(
            message=(
                f"Generated instructions ({len(generation_instructions)} chars) exceed supported "
                f"{max_prompt_chars}-char limit without dropping mandatory architectural constraints."
            )
        )

    if negative_prompt is not None and len(negative_prompt) > 2000:
        raise AIInvalidInputError(
            message="Negative prompt exceeds maximum supported 2000-character bound."
        )

    for text_field in (generation_instructions, negative_prompt or ""):
        if _LEAKED_CREDENTIAL_OR_URL_RE.search(text_field):
            raise AIInvalidInputError(
                message="Generated prompt package failed secret and signed-URL leakage checks."
            )

    for rule in plan.mandatory_preservation_constraints:
        if rule.instruction not in generation_instructions:
            raise AIInvalidInputError(
                message="Mandatory architectural preservation constraint missing from rendered prompt."
            )


def compute_reproducibility_sha256(
    *,
    prompt_package_schema_version: str,
    prompt_template_version: str,
    style_definition_version: str,
    provider_formatter_version: str,
    provider: str,
    model_id: str,
    source_image_identity: str,
    room_analysis_version: str,
    design_plan: DesignPlan,
    generation_instructions: str,
    negative_prompt: str | None,
    supported_options: dict[str, Any],
) -> str:
    """Computes a deterministic canonical SHA-256 fingerprint excluding volatile timestamps.

    Note: identical prompt fingerprints do NOT guarantee identical generated images across stochastic runs.
    """
    canonical_payload = {
        "prompt_package_schema_version": prompt_package_schema_version,
        "prompt_template_version": prompt_template_version,
        "style_definition_version": style_definition_version,
        "provider_formatter_version": provider_formatter_version,
        "provider": provider,
        "model_id": model_id,
        "source_image_identity": source_image_identity,
        "room_analysis_version": room_analysis_version,
        "design_plan": design_plan.model_dump(mode="json"),
        "generation_instructions": generation_instructions,
        "negative_prompt": negative_prompt,
        "supported_options": supported_options,
    }
    encoded = json.dumps(canonical_payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()
