"""Operation fingerprinting, idempotency conflict detection, and duplicate-billing safeguards."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import hashlib
import json
from typing import Literal, Protocol
from uuid import UUID

from app.ai.errors import AIOutcomeUnknownError
from app.ai.generation.schemas import GenerationPipelineRequest, GenerationResult
from app.core.errors import IdempotencyConflictError

GenerationIdempotencyState = Literal["in_flight", "succeeded", "uncertain"]


def compute_generation_operation_fingerprint(
    request: GenerationPipelineRequest,
    *,
    provider: str,
    model_id: str,
) -> str:
    """Computes a canonical SHA-256 fingerprint binding user, room, photo, prompt, and model."""
    opts = request.prompt_package.supported_generation_options
    payload = {
        "user_id": str(request.user_id),
        "project_id": str(request.project.id),
        "room_id": str(request.room.id),
        "source_image_sha256": request.room_analysis.provenance.source_image_sha256.lower(),
        "prompt_reproducibility_sha256": (
            request.prompt_package.provenance.reproducibility_sha256.lower()
        ),
        "provider": provider.strip().lower(),
        "model_id": model_id.strip().lower(),
        "output_count": opts.output_count,
        "output_format": opts.output_format,
        "aspect_ratio": opts.aspect_ratio,
        "target_resolution": opts.target_resolution,
        "seed": request.seed,
    }
    serialized = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class GenerationIdempotencyRecord:
    """Tracked generation idempotency state preventing unsafe replay or conflicting reuse."""

    user_id: UUID
    idempotency_key: str
    operation_fingerprint: str
    state: GenerationIdempotencyState
    request_id: str
    provider_request_id: str | None = None
    result: GenerationResult | None = None


class GenerationIdempotencyStore(Protocol):
    """Abstract idempotency coordinator pluggable with future PostgreSQL durability (PART 12.8)."""

    async def begin_operation(
        self,
        *,
        user_id: UUID,
        idempotency_key: str,
        operation_fingerprint: str,
        request_id: str,
    ) -> GenerationIdempotencyRecord | None:
        """Claims an operation key or returns an existing succeeded record.

        Raises IdempotencyConflictError on concurrent duplicates or mismatched payloads,
        and AIOutcomeUnknownError if an earlier billable invocation ended uncertainly.
        """
        ...

    async def record_success(
        self,
        *,
        user_id: UUID,
        idempotency_key: str,
        operation_fingerprint: str,
        result: GenerationResult,
    ) -> None:
        """Records a verified generation completion and its provider request identifier."""
        ...

    async def record_uncertain(
        self,
        *,
        user_id: UUID,
        idempotency_key: str,
        operation_fingerprint: str,
        provider_request_id: str | None = None,
    ) -> None:
        """Locks the key after an uncertain timeout/outcome so blind retries are prevented."""
        ...

    async def release_on_confirmed_failure(
        self,
        *,
        user_id: UUID,
        idempotency_key: str,
        operation_fingerprint: str,
    ) -> None:
        """Releases an in-flight lock ONLY when failure was confirmed pre-billing / safe."""
        ...


class InMemoryGenerationIdempotencyStore:
    """Process-local async-locked idempotency store for controlled tests and internal isolation."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._records: dict[tuple[UUID, str], GenerationIdempotencyRecord] = {}

    async def begin_operation(
        self,
        *,
        user_id: UUID,
        idempotency_key: str,
        operation_fingerprint: str,
        request_id: str,
    ) -> GenerationIdempotencyRecord | None:
        key = (user_id, idempotency_key)
        async with self._lock:
            existing = self._records.get(key)
            if existing is None:
                self._records[key] = GenerationIdempotencyRecord(
                    user_id=user_id,
                    idempotency_key=idempotency_key,
                    operation_fingerprint=operation_fingerprint,
                    state="in_flight",
                    request_id=request_id,
                )
                return None

            if existing.operation_fingerprint != operation_fingerprint:
                raise IdempotencyConflictError(
                    message=(
                        "Idempotency key conflicts with a different room, photo, prompt, or generation configuration."
                    )
                )

            if existing.state == "in_flight":
                raise IdempotencyConflictError(
                    message="Duplicate concurrent image generation submission with the same idempotency key is already running."
                )

            if existing.state == "uncertain":
                raise AIOutcomeUnknownError(
                    message=(
                        "Previous generation attempt for this idempotency key ended with an uncertain billable outcome; "
                        "automatic replay is blocked pending provider reconciliation."
                    ),
                    provider_request_id=existing.provider_request_id,
                )

            return existing

    async def record_success(
        self,
        *,
        user_id: UUID,
        idempotency_key: str,
        operation_fingerprint: str,
        result: GenerationResult,
    ) -> None:
        key = (user_id, idempotency_key)
        async with self._lock:
            current = self._records.get(key)
            if current is None or current.operation_fingerprint != operation_fingerprint:
                return
            self._records[key] = GenerationIdempotencyRecord(
                user_id=user_id,
                idempotency_key=idempotency_key,
                operation_fingerprint=operation_fingerprint,
                state="succeeded",
                request_id=result.provenance.request_id,
                provider_request_id=result.provenance.provider_request_id,
                result=result,
            )

    async def record_uncertain(
        self,
        *,
        user_id: UUID,
        idempotency_key: str,
        operation_fingerprint: str,
        provider_request_id: str | None = None,
    ) -> None:
        key = (user_id, idempotency_key)
        async with self._lock:
            current = self._records.get(key)
            if current is None or current.operation_fingerprint != operation_fingerprint:
                return
            self._records[key] = GenerationIdempotencyRecord(
                user_id=user_id,
                idempotency_key=idempotency_key,
                operation_fingerprint=operation_fingerprint,
                state="uncertain",
                request_id=current.request_id,
                provider_request_id=provider_request_id,
                result=None,
            )

    async def release_on_confirmed_failure(
        self,
        *,
        user_id: UUID,
        idempotency_key: str,
        operation_fingerprint: str,
    ) -> None:
        key = (user_id, idempotency_key)
        async with self._lock:
            current = self._records.get(key)
            if (
                current is not None
                and current.operation_fingerprint == operation_fingerprint
                and current.state == "in_flight"
            ):
                self._records.pop(key, None)

    def get_record(self, *, user_id: UUID, idempotency_key: str) -> GenerationIdempotencyRecord | None:
        """Non-mutating synchronous inspection helper for diagnostics and unit tests."""
        return self._records.get((user_id, idempotency_key))
