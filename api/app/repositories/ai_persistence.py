"""PostgreSQL repositories for user-scoped AI persistence reads and trusted service_role RPCs."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, NoReturn
from uuid import UUID

import httpx
from postgrest.exceptions import APIError as PostgrestAPIError
from supabase import AsyncClient

from app.core.config import Settings
from app.core.errors import (
    AuthenticationError,
    DatabaseServiceUnavailableError,
    GeneratedDesignNotFoundError,
    IdempotencyConflictError,
    ImageStateConflictError,
    PersistencePayloadUnsafeError,
    PersistenceStateConflictError,
    ProjectStateConflictError,
    RoomNotFoundError,
)
from app.core.logging import get_logger
from app.integrations.supabase import create_storage_admin_supabase_client
from app.schemas.design_persistence import (
    AIOperationCategory,
    AIOperationOutcome,
    AIUsageRecord,
    AllowedDesignMime,
    DesignGenerationRequestRecord,
    GeneratedDesignRecord,
    GenerationRequestStatus,
    GeometryEvaluationMethodName,
    GeometryEvaluationRecord,
    GeometryStatus,
    PublicationStatus,
    RoomAnalysisRecord,
    RoomAnalysisStatus,
    RoomImageVersionRecord,
    SuitabilityStatus,
    TechnicalStatus,
    assert_safe_persistence_json,
)

_logger = get_logger("ruumivo.api.repositories.ai_persistence")

_ROOM_IMAGE_VERSION_COLUMNS = (
    "id, room_id, project_id, user_id, version_number, storage_path, content_type, "
    "width, height, size_bytes, content_sha256, is_legacy_backfill, is_current, "
    "superseded_at, deleted_at, created_at, updated_at"
)
_ROOM_ANALYSIS_COLUMNS = (
    "id, room_image_version_id, room_id, user_id, provider, model, schema_version, "
    "instruction_version, provider_request_id, analysis_data, image_suitability, "
    "analysis_status, failure_code, processing_duration_ms, is_simulated, created_at"
)
_GENERATION_REQUEST_COLUMNS = (
    "id, user_id, project_id, room_id, room_image_version_id, room_analysis_id, "
    "background_job_id, interior_style_id, provider, model, preference_snapshot, "
    "design_plan_snapshot, prompt_template_version, style_definition_version, "
    "prompt_package_schema_version, generation_policy_version, prompt_fingerprint, "
    "requested_output_count, idempotency_key, request_fingerprint, request_status, "
    "provider_request_id, is_simulated, created_at, updated_at"
)
_GENERATED_DESIGN_COLUMNS = (
    "id, generation_request_id, user_id, project_id, room_id, room_image_version_id, "
    "output_index, storage_path, content_type, width, height, size_bytes, content_sha256, "
    "provider_output_id, technical_validation_status, geometry_validation_status, "
    "authoritative_geometry_evaluation_id, publication_status, is_saved, is_simulated, "
    "storage_verified_at, deleted_at, created_at, updated_at"
)
_GEOMETRY_EVALUATION_COLUMNS = (
    "id, generated_design_id, user_id, schema_version, evaluation_policy_version, "
    "evaluation_method, acceptance_status, provider, model, provider_request_id, "
    "evaluation_data, processing_duration_ms, is_simulated, created_at"
)
_AI_USAGE_COLUMNS = (
    "id, user_id, generation_request_id, room_analysis_id, geometry_evaluation_id, "
    "operation_id, attempt_number, operation_type, provider, model, provider_request_id, "
    "operation_status, usage_data, estimated_cost, actual_cost, billing_currency, "
    "pricing_reference_version, processing_duration_ms, is_simulated, created_at"
)


def _raise_for_postgrest(exc: PostgrestAPIError, *, operation: str) -> NoReturn:
    code = str(exc.code or "")
    if code in {"PGRST301", "PGRST302"}:
        raise AuthenticationError(
            message="Authentication token could not be accepted by the database."
        ) from exc
    if code in {"23514"}:
        raise PersistencePayloadUnsafeError(
            message="Persistence payload rejected by database integrity check."
        ) from exc
    _logger.error("AI persistence DB call failed (op=%s, code=%s)", operation, code or "unknown")
    raise DatabaseServiceUnavailableError() from exc


def _normalize_usage_row(row: dict[str, Any]) -> AIUsageRecord:
    normalized = dict(row)
    for col in ("estimated_cost", "actual_cost"):
        val = normalized.get(col)
        if val is not None and not isinstance(val, Decimal):
            normalized[col] = Decimal(str(val))
    return AIUsageRecord.model_validate(normalized)


class AIPersistenceRepository:
    """Separates user-scoped RLS reads from trusted service_role RPC mutations."""

    def __init__(
        self,
        *,
        settings: Settings,
        user_client: AsyncClient | None = None,
        admin_client: AsyncClient | None = None,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._settings = settings
        self._user_client = user_client
        self._admin_client = admin_client
        self._http_client = http_client

    async def _get_admin_client(self) -> AsyncClient:
        if self._admin_client is None:
            self._admin_client = await create_storage_admin_supabase_client(
                self._settings,
                http_client=self._http_client,
            )
        return self._admin_client

    def _require_user_client(self) -> AsyncClient:
        if self._user_client is None:
            raise AuthenticationError(
                message="User-scoped Supabase client is required for RLS queries."
            )
        return self._user_client

    async def _run_rpc(self, *, rpc_name: str, params: dict[str, Any]) -> dict[str, Any]:
        client = await self._get_admin_client()
        try:
            response = await client.rpc(rpc_name, params).execute()
        except PostgrestAPIError as exc:
            _raise_for_postgrest(exc, operation=rpc_name)
        except (httpx.TimeoutException, httpx.RequestError) as exc:
            _logger.error("RPC transport error (rpc=%s, err=%s)", rpc_name, type(exc).__name__)
            raise DatabaseServiceUnavailableError() from exc

        data = response.data if response is not None else None
        if not isinstance(data, dict):
            _logger.error("Unexpected non-object payload returned by RPC %s", rpc_name)
            raise DatabaseServiceUnavailableError()
        return data

    # ------------------------------------------------------------------
    # User-scoped RLS Read Operations
    # ------------------------------------------------------------------
    async def list_room_image_versions_for_user(
        self,
        *,
        user_id: UUID,
        room_id: UUID,
        include_deleted: bool = False,
        limit: int = 50,
    ) -> list[RoomImageVersionRecord]:
        client = self._require_user_client()
        query = (
            client.table("room_image_versions")
            .select(_ROOM_IMAGE_VERSION_COLUMNS)
            .eq("user_id", str(user_id))
            .eq("room_id", str(room_id))
        )
        if not include_deleted:
            query = query.is_("deleted_at", "null")
        try:
            resp = await query.order("version_number", desc=True).limit(limit).execute()
        except PostgrestAPIError as exc:
            _raise_for_postgrest(exc, operation="list_room_image_versions")
        except (httpx.TimeoutException, httpx.RequestError) as exc:
            raise DatabaseServiceUnavailableError() from exc
        rows = resp.data if isinstance(resp.data, list) else []
        return [RoomImageVersionRecord.model_validate(row) for row in rows if isinstance(row, dict)]

    async def get_current_room_image_version_for_user(
        self,
        *,
        user_id: UUID,
        room_id: UUID,
    ) -> RoomImageVersionRecord | None:
        client = self._require_user_client()
        try:
            resp = await (
                client.table("room_image_versions")
                .select(_ROOM_IMAGE_VERSION_COLUMNS)
                .eq("user_id", str(user_id))
                .eq("room_id", str(room_id))
                .eq("is_current", True)
                .is_("deleted_at", "null")
                .limit(1)
                .execute()
            )
        except PostgrestAPIError as exc:
            _raise_for_postgrest(exc, operation="get_current_room_image_version")
        except (httpx.TimeoutException, httpx.RequestError) as exc:
            raise DatabaseServiceUnavailableError() from exc
        rows = resp.data if isinstance(resp.data, list) else []
        if not rows or not isinstance(rows[0], dict):
            return None
        return RoomImageVersionRecord.model_validate(rows[0])

    async def get_room_analysis_for_user(
        self,
        *,
        user_id: UUID,
        analysis_id: UUID,
    ) -> RoomAnalysisRecord | None:
        client = self._require_user_client()
        try:
            resp = await (
                client.table("room_analyses")
                .select(_ROOM_ANALYSIS_COLUMNS)
                .eq("user_id", str(user_id))
                .eq("id", str(analysis_id))
                .limit(1)
                .execute()
            )
        except PostgrestAPIError as exc:
            _raise_for_postgrest(exc, operation="get_room_analysis")
        except (httpx.TimeoutException, httpx.RequestError) as exc:
            raise DatabaseServiceUnavailableError() from exc
        rows = resp.data if isinstance(resp.data, list) else []
        if not rows or not isinstance(rows[0], dict):
            return None
        return RoomAnalysisRecord.model_validate(rows[0])

    async def list_room_analyses_for_version(
        self,
        *,
        user_id: UUID,
        room_image_version_id: UUID,
        limit: int = 20,
    ) -> list[RoomAnalysisRecord]:
        client = self._require_user_client()
        try:
            resp = await (
                client.table("room_analyses")
                .select(_ROOM_ANALYSIS_COLUMNS)
                .eq("user_id", str(user_id))
                .eq("room_image_version_id", str(room_image_version_id))
                .order("created_at", desc=True)
                .limit(limit)
                .execute()
            )
        except PostgrestAPIError as exc:
            _raise_for_postgrest(exc, operation="list_room_analyses_for_version")
        except (httpx.TimeoutException, httpx.RequestError) as exc:
            raise DatabaseServiceUnavailableError() from exc
        rows = resp.data if isinstance(resp.data, list) else []
        return [RoomAnalysisRecord.model_validate(row) for row in rows if isinstance(row, dict)]

    async def get_generation_request_for_user(
        self,
        *,
        user_id: UUID,
        request_id: UUID,
    ) -> DesignGenerationRequestRecord | None:
        client = self._require_user_client()
        try:
            resp = await (
                client.table("design_generation_requests")
                .select(_GENERATION_REQUEST_COLUMNS)
                .eq("user_id", str(user_id))
                .eq("id", str(request_id))
                .limit(1)
                .execute()
            )
        except PostgrestAPIError as exc:
            _raise_for_postgrest(exc, operation="get_generation_request")
        except (httpx.TimeoutException, httpx.RequestError) as exc:
            raise DatabaseServiceUnavailableError() from exc
        rows = resp.data if isinstance(resp.data, list) else []
        if not rows or not isinstance(rows[0], dict):
            return None
        return DesignGenerationRequestRecord.model_validate(rows[0])

    async def get_generated_design_for_user(
        self,
        *,
        user_id: UUID,
        design_id: UUID,
    ) -> GeneratedDesignRecord | None:
        client = self._require_user_client()
        try:
            resp = await (
                client.table("generated_designs")
                .select(_GENERATED_DESIGN_COLUMNS)
                .eq("user_id", str(user_id))
                .eq("id", str(design_id))
                .limit(1)
                .execute()
            )
        except PostgrestAPIError as exc:
            _raise_for_postgrest(exc, operation="get_generated_design")
        except (httpx.TimeoutException, httpx.RequestError) as exc:
            raise DatabaseServiceUnavailableError() from exc
        rows = resp.data if isinstance(resp.data, list) else []
        if not rows or not isinstance(rows[0], dict):
            return None
        return GeneratedDesignRecord.model_validate(rows[0])

    async def list_generated_designs_for_room(
        self,
        *,
        user_id: UUID,
        room_id: UUID,
        publication_statuses: tuple[PublicationStatus, ...] | None = None,
        limit: int = 50,
    ) -> list[GeneratedDesignRecord]:
        client = self._require_user_client()
        query = (
            client.table("generated_designs")
            .select(_GENERATED_DESIGN_COLUMNS)
            .eq("user_id", str(user_id))
            .eq("room_id", str(room_id))
            .is_("deleted_at", "null")
        )
        if publication_statuses:
            query = query.in_("publication_status", list(publication_statuses))
        try:
            resp = await query.order("created_at", desc=True).limit(limit).execute()
        except PostgrestAPIError as exc:
            _raise_for_postgrest(exc, operation="list_generated_designs_for_room")
        except (httpx.TimeoutException, httpx.RequestError) as exc:
            raise DatabaseServiceUnavailableError() from exc
        rows = resp.data if isinstance(resp.data, list) else []
        return [GeneratedDesignRecord.model_validate(row) for row in rows if isinstance(row, dict)]

    async def list_geometry_evaluations_for_design(
        self,
        *,
        user_id: UUID,
        generated_design_id: UUID,
        limit: int = 20,
    ) -> list[GeometryEvaluationRecord]:
        client = self._require_user_client()
        try:
            resp = await (
                client.table("geometry_evaluations")
                .select(_GEOMETRY_EVALUATION_COLUMNS)
                .eq("user_id", str(user_id))
                .eq("generated_design_id", str(generated_design_id))
                .order("created_at", desc=True)
                .limit(limit)
                .execute()
            )
        except PostgrestAPIError as exc:
            _raise_for_postgrest(exc, operation="list_geometry_evaluations_for_design")
        except (httpx.TimeoutException, httpx.RequestError) as exc:
            raise DatabaseServiceUnavailableError() from exc
        rows = resp.data if isinstance(resp.data, list) else []
        return [GeometryEvaluationRecord.model_validate(row) for row in rows if isinstance(row, dict)]

    async def list_usage_records_for_user(
        self,
        *,
        user_id: UUID,
        generation_request_id: UUID | None = None,
        limit: int = 50,
    ) -> list[AIUsageRecord]:
        client = self._require_user_client()
        query = (
            client.table("ai_usage_records")
            .select(_AI_USAGE_COLUMNS)
            .eq("user_id", str(user_id))
        )
        if generation_request_id is not None:
            query = query.eq("generation_request_id", str(generation_request_id))
        try:
            resp = await query.order("created_at", desc=True).limit(limit).execute()
        except PostgrestAPIError as exc:
            _raise_for_postgrest(exc, operation="list_usage_records")
        except (httpx.TimeoutException, httpx.RequestError) as exc:
            raise DatabaseServiceUnavailableError() from exc
        rows = resp.data if isinstance(resp.data, list) else []
        return [_normalize_usage_row(row) for row in rows if isinstance(row, dict)]

    # ------------------------------------------------------------------
    # Trusted Service-Role RPC Operations
    # ------------------------------------------------------------------
    async def record_room_image_version_and_set_current(
        self,
        *,
        user_id: UUID,
        project_id: UUID,
        room_id: UUID,
        new_path: str,
        expected_old_path: str | None,
        content_type: AllowedDesignMime = "image/jpeg",
        width: int | None = None,
        height: int | None = None,
        size_bytes: int | None = None,
        content_sha256: str | None = None,
        is_legacy_backfill: bool = False,
    ) -> dict[str, Any]:
        """Atomically creates next room_image_versions row and updates rooms CAS pointers."""
        return await self._run_rpc(
            rpc_name="record_room_image_version_and_set_current",
            params={
                "p_user_id": str(user_id),
                "p_project_id": str(project_id),
                "p_room_id": str(room_id),
                "p_new_path": new_path,
                "p_expected_old_path": expected_old_path,
                "p_content_type": content_type,
                "p_width": width,
                "p_height": height,
                "p_size_bytes": size_bytes,
                "p_content_sha256": content_sha256,
                "p_is_legacy_backfill": is_legacy_backfill,
            },
        )

    async def record_room_analysis(
        self,
        *,
        user_id: UUID,
        room_id: UUID,
        room_image_version_id: UUID,
        provider: str,
        model: str,
        schema_version: str,
        instruction_version: str,
        provider_request_id: str | None,
        analysis_data: dict[str, Any],
        image_suitability: SuitabilityStatus,
        analysis_status: RoomAnalysisStatus,
        failure_code: str | None = None,
        processing_duration_ms: int = 0,
        is_simulated: bool = False,
    ) -> RoomAnalysisRecord:
        safe_data = assert_safe_persistence_json(
            analysis_data,
            field_name="analysis_data",
            max_bytes=131072,
        )
        data = await self._run_rpc(
            rpc_name="record_room_analysis",
            params={
                "p_user_id": str(user_id),
                "p_room_id": str(room_id),
                "p_room_image_version_id": str(room_image_version_id),
                "p_provider": provider,
                "p_model": model,
                "p_schema_version": schema_version,
                "p_instruction_version": instruction_version,
                "p_provider_request_id": provider_request_id,
                "p_analysis_data": safe_data,
                "p_image_suitability": image_suitability,
                "p_analysis_status": analysis_status,
                "p_failure_code": failure_code,
                "p_processing_duration_ms": processing_duration_ms,
                "p_is_simulated": is_simulated,
            },
        )
        outcome = data.get("outcome")
        if outcome == "not_found":
            raise RoomNotFoundError()
        if outcome == "project_archived":
            raise ProjectStateConflictError(
                message="Archived projects are read-only and cannot persist room analysis."
            )
        if outcome == "version_deleted":
            raise ImageStateConflictError(
                message="Source room image version has been deleted and cannot accept analysis."
            )
        row = data.get("analysis")
        if outcome != "recorded" or not isinstance(row, dict):
            raise DatabaseServiceUnavailableError()
        return RoomAnalysisRecord.model_validate(row)

    async def create_generation_request(
        self,
        *,
        user_id: UUID,
        project_id: UUID,
        room_id: UUID,
        room_image_version_id: UUID,
        room_analysis_id: UUID | None,
        background_job_id: UUID | None,
        interior_style_id: UUID | None,
        provider: str,
        model: str,
        preference_snapshot: dict[str, Any],
        design_plan_snapshot: dict[str, Any],
        prompt_template_version: str,
        style_definition_version: str,
        prompt_package_schema_version: str,
        generation_policy_version: str,
        prompt_fingerprint: str,
        requested_output_count: int,
        idempotency_key: str | None,
        request_fingerprint: str,
        is_simulated: bool = False,
    ) -> tuple[DesignGenerationRequestRecord, bool]:
        """Creates generation request or replays exact idempotent hit; raises on key mismatch."""
        safe_pref = assert_safe_persistence_json(
            preference_snapshot,
            field_name="preference_snapshot",
            max_bytes=65536,
        )
        safe_plan = assert_safe_persistence_json(
            design_plan_snapshot,
            field_name="design_plan_snapshot",
            max_bytes=131072,
        )
        data = await self._run_rpc(
            rpc_name="create_design_generation_request",
            params={
                "p_user_id": str(user_id),
                "p_project_id": str(project_id),
                "p_room_id": str(room_id),
                "p_room_image_version_id": str(room_image_version_id),
                "p_room_analysis_id": str(room_analysis_id) if room_analysis_id else None,
                "p_background_job_id": str(background_job_id) if background_job_id else None,
                "p_interior_style_id": str(interior_style_id) if interior_style_id else None,
                "p_provider": provider,
                "p_model": model,
                "p_preference_snapshot": safe_pref,
                "p_design_plan_snapshot": safe_plan,
                "p_prompt_template_version": prompt_template_version,
                "p_style_definition_version": style_definition_version,
                "p_prompt_package_schema_version": prompt_package_schema_version,
                "p_generation_policy_version": generation_policy_version,
                "p_prompt_fingerprint": prompt_fingerprint.lower(),
                "p_requested_output_count": requested_output_count,
                "p_idempotency_key": idempotency_key,
                "p_request_fingerprint": request_fingerprint.lower(),
                "p_is_simulated": is_simulated,
            },
        )
        outcome = data.get("outcome")
        if outcome == "idempotency_conflict":
            raise IdempotencyConflictError(
                message="Generation idempotency_key was previously used with different design parameters."
            )
        if outcome == "not_found":
            raise RoomNotFoundError()
        if outcome == "project_archived":
            raise ProjectStateConflictError(
                message="Archived projects are read-only and cannot create design generation requests."
            )
        if outcome == "version_deleted":
            raise ImageStateConflictError(
                message="Referenced room image version has been deleted."
            )
        row = data.get("request")
        if outcome not in {"created", "idempotent_hit"} or not isinstance(row, dict):
            raise DatabaseServiceUnavailableError()
        return DesignGenerationRequestRecord.model_validate(row), outcome == "idempotent_hit"

    async def transition_generation_request_status(
        self,
        *,
        user_id: UUID,
        request_id: UUID,
        new_status: GenerationRequestStatus,
        provider_request_id: str | None = None,
        expected_status: GenerationRequestStatus | None = None,
    ) -> DesignGenerationRequestRecord:
        data = await self._run_rpc(
            rpc_name="transition_generation_request_status",
            params={
                "p_user_id": str(user_id),
                "p_request_id": str(request_id),
                "p_new_status": new_status,
                "p_provider_request_id": provider_request_id,
                "p_expected_status": expected_status,
            },
        )
        outcome = data.get("outcome")
        if outcome == "not_found":
            raise GeneratedDesignNotFoundError(message="Generation request was not found.")
        if outcome == "conflict":
            raise PersistenceStateConflictError(
                message="Generation request status transition conflicts with current state."
            )
        row = data.get("request")
        if outcome != "updated" or not isinstance(row, dict):
            raise DatabaseServiceUnavailableError()
        return DesignGenerationRequestRecord.model_validate(row)

    async def reserve_generated_design(
        self,
        *,
        design_id: UUID,
        user_id: UUID,
        generation_request_id: UUID,
        output_index: int,
        storage_path: str,
        content_type: AllowedDesignMime,
        width: int,
        height: int,
        size_bytes: int,
        content_sha256: str,
        provider_output_id: str | None = None,
        technical_validation_status: TechnicalStatus = "passed",
        is_simulated: bool = False,
    ) -> GeneratedDesignRecord:
        data = await self._run_rpc(
            rpc_name="reserve_generated_design_record",
            params={
                "p_design_id": str(design_id),
                "p_user_id": str(user_id),
                "p_generation_request_id": str(generation_request_id),
                "p_output_index": output_index,
                "p_storage_path": storage_path,
                "p_content_type": content_type,
                "p_width": width,
                "p_height": height,
                "p_size_bytes": size_bytes,
                "p_content_sha256": content_sha256.lower(),
                "p_provider_output_id": provider_output_id,
                "p_technical_validation_status": technical_validation_status,
                "p_is_simulated": is_simulated,
            },
        )
        outcome = data.get("outcome")
        if outcome == "not_found":
            raise GeneratedDesignNotFoundError(message="Parent generation request was not found.")
        if outcome in {"invalid_output_index", "duplicate_output_index"}:
            raise PersistenceStateConflictError(
                message=f"Generated design reservation conflict ({outcome})."
            )
        row = data.get("design")
        if outcome != "reserved" or not isinstance(row, dict):
            raise DatabaseServiceUnavailableError()
        return GeneratedDesignRecord.model_validate(row)

    async def finalize_generated_design_storage(
        self,
        *,
        user_id: UUID,
        design_id: UUID,
        target_publication_status: PublicationStatus,
    ) -> GeneratedDesignRecord:
        data = await self._run_rpc(
            rpc_name="finalize_generated_design_storage",
            params={
                "p_user_id": str(user_id),
                "p_design_id": str(design_id),
                "p_target_publication_status": target_publication_status,
            },
        )
        outcome = data.get("outcome")
        if outcome == "not_found":
            raise GeneratedDesignNotFoundError()
        if outcome in {"conflict", "policy_rejected", "invalid_status"}:
            raise PersistenceStateConflictError(
                message=f"Generated design finalization rejected ({outcome})."
            )
        row = data.get("design")
        if outcome != "finalized" or not isinstance(row, dict):
            raise DatabaseServiceUnavailableError()
        return GeneratedDesignRecord.model_validate(row)

    async def record_geometry_evaluation(
        self,
        *,
        user_id: UUID,
        generated_design_id: UUID,
        schema_version: str,
        evaluation_policy_version: str,
        evaluation_method: GeometryEvaluationMethodName,
        acceptance_status: GeometryStatus,
        evaluation_data: dict[str, Any],
        processing_duration_ms: int,
        provider: str | None = None,
        model: str | None = None,
        provider_request_id: str | None = None,
        is_simulated: bool = False,
    ) -> tuple[GeometryEvaluationRecord, GeneratedDesignRecord]:
        safe_data = assert_safe_persistence_json(
            evaluation_data,
            field_name="evaluation_data",
            max_bytes=131072,
        )
        data = await self._run_rpc(
            rpc_name="record_geometry_evaluation",
            params={
                "p_user_id": str(user_id),
                "p_generated_design_id": str(generated_design_id),
                "p_schema_version": schema_version,
                "p_evaluation_policy_version": evaluation_policy_version,
                "p_evaluation_method": evaluation_method,
                "p_acceptance_status": acceptance_status,
                "p_provider": provider,
                "p_model": model,
                "p_provider_request_id": provider_request_id,
                "p_evaluation_data": safe_data,
                "p_processing_duration_ms": processing_duration_ms,
                "p_is_simulated": is_simulated,
            },
        )
        outcome = data.get("outcome")
        if outcome == "not_found":
            raise GeneratedDesignNotFoundError()
        if outcome == "design_deleted":
            raise PersistenceStateConflictError(
                message="Cannot record geometry evaluation for deleted generated design."
            )
        eval_row = data.get("evaluation")
        design_row = data.get("design")
        if outcome != "recorded" or not isinstance(eval_row, dict) or not isinstance(design_row, dict):
            raise DatabaseServiceUnavailableError()
        return (
            GeometryEvaluationRecord.model_validate(eval_row),
            GeneratedDesignRecord.model_validate(design_row),
        )

    async def begin_generated_design_deletion(
        self,
        *,
        user_id: UUID,
        design_id: UUID,
    ) -> tuple[str, GeneratedDesignRecord | None]:
        data = await self._run_rpc(
            rpc_name="begin_generated_design_deletion",
            params={"p_user_id": str(user_id), "p_design_id": str(design_id)},
        )
        outcome = data.get("outcome")
        if outcome == "not_found":
            raise GeneratedDesignNotFoundError()
        if outcome == "project_archived":
            raise ProjectStateConflictError(
                message="Archived projects are read-only and generated designs cannot be deleted."
            )
        row = data.get("design")
        if outcome not in {"deletion_pending", "already_deleted"} or not isinstance(row, dict):
            raise DatabaseServiceUnavailableError()
        return str(outcome), GeneratedDesignRecord.model_validate(row)

    async def complete_generated_design_deletion(
        self,
        *,
        user_id: UUID,
        design_id: UUID,
    ) -> GeneratedDesignRecord:
        data = await self._run_rpc(
            rpc_name="complete_generated_design_deletion",
            params={"p_user_id": str(user_id), "p_design_id": str(design_id)},
        )
        outcome = data.get("outcome")
        if outcome == "not_found":
            raise GeneratedDesignNotFoundError()
        if outcome == "conflict":
            raise PersistenceStateConflictError(
                message="Generated design cannot complete deletion from its current status."
            )
        row = data.get("design")
        if outcome not in {"deleted", "already_deleted"} or not isinstance(row, dict):
            raise DatabaseServiceUnavailableError()
        return GeneratedDesignRecord.model_validate(row)

    async def set_generated_design_saved(
        self,
        *,
        user_id: UUID,
        design_id: UUID,
        is_saved: bool,
    ) -> GeneratedDesignRecord:
        data = await self._run_rpc(
            rpc_name="set_generated_design_saved",
            params={
                "p_user_id": str(user_id),
                "p_design_id": str(design_id),
                "p_is_saved": is_saved,
            },
        )
        outcome = data.get("outcome")
        if outcome == "not_found":
            raise GeneratedDesignNotFoundError()
        if outcome == "project_archived":
            raise ProjectStateConflictError(
                message="Archived project generated designs cannot be modified."
            )
        if outcome == "conflict":
            raise PersistenceStateConflictError(
                message="Only available or private_review generated designs can be saved."
            )
        row = data.get("design")
        if outcome != "updated" or not isinstance(row, dict):
            raise DatabaseServiceUnavailableError()
        return GeneratedDesignRecord.model_validate(row)

    async def record_ai_usage(
        self,
        *,
        user_id: UUID,
        operation_id: UUID,
        attempt_number: int,
        operation_type: AIOperationCategory,
        provider: str,
        model: str,
        operation_status: AIOperationOutcome,
        usage_data: dict[str, Any] | None = None,
        generation_request_id: UUID | None = None,
        room_analysis_id: UUID | None = None,
        geometry_evaluation_id: UUID | None = None,
        provider_request_id: str | None = None,
        estimated_cost: Decimal | None = None,
        actual_cost: Decimal | None = None,
        billing_currency: str = "USD",
        pricing_reference_version: str | None = None,
        processing_duration_ms: int = 0,
        is_simulated: bool = False,
    ) -> tuple[AIUsageRecord, bool]:
        safe_usage = assert_safe_persistence_json(
            usage_data or {},
            field_name="usage_data",
            max_bytes=32768,
        )
        data = await self._run_rpc(
            rpc_name="record_ai_usage",
            params={
                "p_user_id": str(user_id),
                "p_operation_id": str(operation_id),
                "p_attempt_number": attempt_number,
                "p_operation_type": operation_type,
                "p_provider": provider,
                "p_model": model,
                "p_operation_status": operation_status,
                "p_usage_data": safe_usage,
                "p_generation_request_id": str(generation_request_id) if generation_request_id else None,
                "p_room_analysis_id": str(room_analysis_id) if room_analysis_id else None,
                "p_geometry_evaluation_id": str(geometry_evaluation_id) if geometry_evaluation_id else None,
                "p_provider_request_id": provider_request_id,
                "p_estimated_cost": str(estimated_cost) if estimated_cost is not None else None,
                "p_actual_cost": str(actual_cost) if actual_cost is not None else None,
                "p_billing_currency": billing_currency,
                "p_pricing_reference_version": pricing_reference_version,
                "p_processing_duration_ms": processing_duration_ms,
                "p_is_simulated": is_simulated,
            },
        )
        outcome = data.get("outcome")
        row = data.get("usage_record")
        if outcome not in {"recorded", "duplicate_ignored"} or not isinstance(row, dict):
            raise DatabaseServiceUnavailableError()
        return _normalize_usage_row(row), outcome == "duplicate_ignored"

    async def find_designs_requiring_reconciliation(
        self,
        *,
        older_than_seconds: int = 900,
        limit: int = 50,
    ) -> tuple[list[GeneratedDesignRecord], list[GeneratedDesignRecord]]:
        data = await self._run_rpc(
            rpc_name="find_designs_requiring_reconciliation",
            params={
                "p_older_than_seconds": older_than_seconds,
                "p_limit": limit,
            },
        )
        pending_raw = data.get("pending_storage_designs") or []
        deleting_raw = data.get("deletion_pending_designs") or []
        return (
            [GeneratedDesignRecord.model_validate(r) for r in pending_raw if isinstance(r, dict)],
            [GeneratedDesignRecord.model_validate(r) for r in deleting_raw if isinstance(r, dict)],
        )
