"""Durable PostgreSQL repository for AI generation workflows, spending ceilings, and worker reads."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, Literal, NoReturn
from uuid import UUID

import httpx
from postgrest.exceptions import APIError as PostgrestAPIError
from supabase import AsyncClient

from app.core.config import Settings
from app.core.errors import AuthenticationError, DatabaseServiceUnavailableError
from app.core.logging import get_logger
from app.integrations.supabase import create_storage_admin_supabase_client
from app.schemas.design_persistence import (
    DesignGenerationRequestRecord,
    DesignGenerationVariationRecord,
    GeneratedDesignRecord,
    GeometryEvaluationRecord,
    RoomAnalysisRecord,
    RoomImageVersionRecord,
)
from app.schemas.generations import (
    DesignAvailability,
    GroupExecutionStatus,
    VariationExecutionStatus,
    WorkflowStage,
)
from app.schemas.jobs import BackgroundJobResponse
from app.schemas.projects import ProjectResponse
from app.schemas.rooms import RoomResponse

_logger = get_logger("ruumivo.api.ai.orchestration.workflow")

_WORKFLOW_COLUMNS = (
    "generation_request_id, background_job_id, user_id, current_stage, group_status, progress_type, "
    "stage_started_at, stage_completed_at, stage_history, design_availability, "
    "available_design_ids, outcome_uncertain, normalized_error_code, user_safe_error_message, "
    "compatible_room_analysis_id, consent_policy_version, created_at, updated_at"
)
_GEN_REQUEST_COLUMNS = (
    "id, user_id, project_id, room_id, room_image_version_id, room_analysis_id, "
    "background_job_id, interior_style_id, variation_mode, provider, model, preference_snapshot, "
    "design_plan_snapshot, prompt_template_version, style_definition_version, "
    "prompt_package_schema_version, generation_policy_version, prompt_fingerprint, "
    "requested_output_count, idempotency_key, request_fingerprint, request_status, "
    "provider_request_id, is_simulated, created_at, updated_at"
)
_VARIATION_COLUMNS = (
    "id, generation_request_id, user_id, project_id, room_id, room_image_version_id, "
    "variation_index, variation_directive_key, interior_style_id, preference_snapshot, "
    "design_plan_snapshot, prompt_template_version, prompt_fingerprint, provider_operation_id, "
    "execution_status, current_stage, progress, geometry_validation_status, design_availability, "
    "design_id, outcome_uncertain, error_code, user_safe_error_message, started_at, completed_at, "
    "created_at, updated_at"
)
_JOB_COLUMNS = (
    "id, project_id, room_id, job_type, status, progress, attempt_count, max_retries, "
    "cancel_requested, error_code, created_at, updated_at, started_at, completed_at"
)
_RIV_COLUMNS = (
    "id, room_id, project_id, user_id, version_number, storage_path, content_type, "
    "width, height, size_bytes, content_sha256, is_legacy_backfill, is_current, "
    "superseded_at, deleted_at, created_at, updated_at"
)
_RA_COLUMNS = (
    "id, room_image_version_id, room_id, user_id, provider, model, schema_version, "
    "instruction_version, provider_request_id, analysis_data, image_suitability, "
    "analysis_status, failure_code, processing_duration_ms, is_simulated, created_at"
)
_DESIGN_COLUMNS = (
    "id, generation_request_id, user_id, project_id, room_id, room_image_version_id, "
    "output_index, storage_path, content_type, width, height, size_bytes, content_sha256, "
    "provider_output_id, technical_validation_status, geometry_validation_status, "
    "authoritative_geometry_evaluation_id, publication_status, is_saved, is_simulated, "
    "storage_verified_at, deleted_at, created_at, updated_at"
)
_GEOM_EVAL_COLUMNS = (
    "id, generated_design_id, user_id, schema_version, evaluation_policy_version, "
    "evaluation_method, acceptance_status, provider, model, provider_request_id, "
    "evaluation_data, processing_duration_ms, is_simulated, created_at"
)


def _raise_for_postgrest(exc: PostgrestAPIError, *, operation: str) -> NoReturn:
    code = str(exc.code or "")
    if code in {"PGRST301", "PGRST302"}:
        raise AuthenticationError(
            message="Authentication token could not be accepted by the database."
        ) from exc
    _logger.error("Workflow DB operation failed (op=%s, code=%s)", operation, code or "unknown")
    raise DatabaseServiceUnavailableError() from exc


def _normalize_room_budget(row: dict[str, Any]) -> RoomResponse:
    norm = dict(row)
    for col in ("budget_min", "budget_max"):
        val = norm.get(col)
        if val is not None and not isinstance(val, Decimal):
            norm[col] = Decimal(str(val)).quantize(Decimal("0.01"))
    return RoomResponse.model_validate(norm)


class AIWorkflowRepository:
    """Separates RLS-scoped API reads from trusted service_role worker orchestration RPCs."""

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
            raise AuthenticationError(message="User-scoped Supabase client required.")
        return self._user_client

    async def _run_rpc(self, *, rpc_name: str, params: dict[str, Any]) -> dict[str, Any]:
        client = await self._get_admin_client()
        try:
            response = await client.rpc(rpc_name, params).execute()
        except PostgrestAPIError as exc:
            _raise_for_postgrest(exc, operation=rpc_name)
        except (httpx.TimeoutException, httpx.RequestError) as exc:
            _logger.error("Workflow RPC transport error (rpc=%s, err=%s)", rpc_name, type(exc).__name__)
            raise DatabaseServiceUnavailableError() from exc
        data = response.data if response is not None else None
        if not isinstance(data, dict):
            _logger.error("Unexpected non-object payload returned by RPC %s", rpc_name)
            raise DatabaseServiceUnavailableError()
        return data

    # ------------------------------------------------------------------
    # User-scoped RLS reads for API endpoints
    # ------------------------------------------------------------------
    async def get_workflow_for_user(
        self,
        *,
        user_id: UUID,
        generation_id: UUID,
    ) -> dict[str, Any] | None:
        client = self._require_user_client()
        try:
            resp = await (
                client.table("design_generation_workflows")
                .select(_WORKFLOW_COLUMNS)
                .eq("user_id", str(user_id))
                .eq("generation_request_id", str(generation_id))
                .limit(1)
                .execute()
            )
        except PostgrestAPIError as exc:
            _raise_for_postgrest(exc, operation="get_workflow_for_user")
        except (httpx.TimeoutException, httpx.RequestError) as exc:
            raise DatabaseServiceUnavailableError() from exc
        rows = resp.data if isinstance(resp.data, list) else []
        return rows[0] if rows and isinstance(rows[0], dict) else None

    async def list_generation_requests_for_room_user(
        self,
        *,
        user_id: UUID,
        project_id: UUID,
        room_id: UUID,
    ) -> list[DesignGenerationRequestRecord]:
        client = self._require_user_client()
        try:
            resp = await (
                client.table("design_generation_requests")
                .select(_GEN_REQUEST_COLUMNS)
                .eq("user_id", str(user_id))
                .eq("project_id", str(project_id))
                .eq("room_id", str(room_id))
                .order("created_at", desc=True)
                .limit(200)
                .execute()
            )
        except PostgrestAPIError as exc:
            _raise_for_postgrest(exc, operation="list_generation_requests_for_room_user")
        except (httpx.TimeoutException, httpx.RequestError) as exc:
            raise DatabaseServiceUnavailableError() from exc
        rows = resp.data if isinstance(resp.data, list) else []
        return [DesignGenerationRequestRecord.model_validate(r) for r in rows if isinstance(r, dict)]

    async def get_generation_request_for_room_user(
        self,
        *,
        user_id: UUID,
        project_id: UUID,
        room_id: UUID,
        generation_id: UUID,
    ) -> DesignGenerationRequestRecord | None:
        client = self._require_user_client()
        try:
            resp = await (
                client.table("design_generation_requests")
                .select(_GEN_REQUEST_COLUMNS)
                .eq("user_id", str(user_id))
                .eq("project_id", str(project_id))
                .eq("room_id", str(room_id))
                .eq("id", str(generation_id))
                .limit(1)
                .execute()
            )
        except PostgrestAPIError as exc:
            _raise_for_postgrest(exc, operation="get_generation_request_for_room_user")
        except (httpx.TimeoutException, httpx.RequestError) as exc:
            raise DatabaseServiceUnavailableError() from exc
        rows = resp.data if isinstance(resp.data, list) else []
        if not rows or not isinstance(rows[0], dict):
            return None
        return DesignGenerationRequestRecord.model_validate(rows[0])

    async def get_job_for_user(
        self,
        *,
        user_id: UUID,
        job_id: UUID,
    ) -> BackgroundJobResponse | None:
        client = self._require_user_client()
        try:
            resp = await (
                client.table("background_jobs")
                .select(_JOB_COLUMNS)
                .eq("user_id", str(user_id))
                .eq("id", str(job_id))
                .limit(1)
                .execute()
            )
        except PostgrestAPIError as exc:
            _raise_for_postgrest(exc, operation="get_job_for_user")
        except (httpx.TimeoutException, httpx.RequestError) as exc:
            raise DatabaseServiceUnavailableError() from exc
        rows = resp.data if isinstance(resp.data, list) else []
        if not rows or not isinstance(rows[0], dict):
            return None
        return BackgroundJobResponse.model_validate(rows[0])

    async def list_publishable_designs_for_room_user(
        self,
        *,
        user_id: UUID,
        project_id: UUID,
        room_id: UUID,
    ) -> list[GeneratedDesignRecord]:
        client = self._require_user_client()
        try:
            resp = await (
                client.table("generated_designs")
                .select(_DESIGN_COLUMNS)
                .eq("user_id", str(user_id))
                .eq("project_id", str(project_id))
                .eq("room_id", str(room_id))
                .eq("publication_status", "available")
                .is_("deleted_at", "null")
                .order("created_at", desc=True)
                .limit(200)
                .execute()
            )
        except PostgrestAPIError as exc:
            _raise_for_postgrest(exc, operation="list_publishable_designs_for_room_user")
        except (httpx.TimeoutException, httpx.RequestError) as exc:
            raise DatabaseServiceUnavailableError() from exc
        rows = resp.data if isinstance(resp.data, list) else []
        return [GeneratedDesignRecord.model_validate(r) for r in rows if isinstance(r, dict)]

    async def get_design_for_room_user(
        self,
        *,
        user_id: UUID,
        project_id: UUID,
        room_id: UUID,
        design_id: UUID,
    ) -> GeneratedDesignRecord | None:
        client = self._require_user_client()
        try:
            resp = await (
                client.table("generated_designs")
                .select(_DESIGN_COLUMNS)
                .eq("user_id", str(user_id))
                .eq("project_id", str(project_id))
                .eq("room_id", str(room_id))
                .eq("id", str(design_id))
                .eq("publication_status", "available")
                .is_("deleted_at", "null")
                .limit(1)
                .execute()
            )
        except PostgrestAPIError as exc:
            _raise_for_postgrest(exc, operation="get_design_for_room_user")
        except (httpx.TimeoutException, httpx.RequestError) as exc:
            raise DatabaseServiceUnavailableError() from exc
        rows = resp.data if isinstance(resp.data, list) else []
        if not rows or not isinstance(rows[0], dict):
            return None
        return GeneratedDesignRecord.model_validate(rows[0])

    async def get_room_image_version_for_room_user(
        self,
        *,
        user_id: UUID,
        project_id: UUID,
        room_id: UUID,
        version_id: UUID,
    ) -> RoomImageVersionRecord | None:
        """Reads an immutable source photograph revision strictly scoped to owner/project/room."""
        client = self._require_user_client()
        try:
            resp = await (
                client.table("room_image_versions")
                .select(_RIV_COLUMNS)
                .eq("user_id", str(user_id))
                .eq("project_id", str(project_id))
                .eq("room_id", str(room_id))
                .eq("id", str(version_id))
                .limit(1)
                .execute()
            )
        except PostgrestAPIError as exc:
            _raise_for_postgrest(exc, operation="get_room_image_version_for_room_user")
        except (httpx.TimeoutException, httpx.RequestError) as exc:
            raise DatabaseServiceUnavailableError() from exc
        rows = resp.data if isinstance(resp.data, list) else []
        if not rows or not isinstance(rows[0], dict):
            return None
        return RoomImageVersionRecord.model_validate(rows[0])

    async def get_geometry_evaluation_for_design_user(
        self,
        *,
        user_id: UUID,
        generated_design_id: UUID,
        evaluation_id: UUID,
    ) -> GeometryEvaluationRecord | None:
        """Reads an authoritative geometry evaluation strictly scoped to caller and design."""
        client = self._require_user_client()
        try:
            resp = await (
                client.table("geometry_evaluations")
                .select(_GEOM_EVAL_COLUMNS)
                .eq("user_id", str(user_id))
                .eq("generated_design_id", str(generated_design_id))
                .eq("id", str(evaluation_id))
                .limit(1)
                .execute()
            )
        except PostgrestAPIError as exc:
            _raise_for_postgrest(exc, operation="get_geometry_evaluation_for_design_user")
        except (httpx.TimeoutException, httpx.RequestError) as exc:
            raise DatabaseServiceUnavailableError() from exc
        rows = resp.data if isinstance(resp.data, list) else []
        if not rows or not isinstance(rows[0], dict):
            return None
        return GeometryEvaluationRecord.model_validate(rows[0])

    # ------------------------------------------------------------------
    # Trusted worker-only admin reads (zero stored user access tokens!)
    # ------------------------------------------------------------------
    async def get_generation_request_admin(
        self,
        *,
        user_id: UUID,
        generation_id: UUID,
    ) -> DesignGenerationRequestRecord | None:
        client = await self._get_admin_client()
        resp = await (
            client.table("design_generation_requests")
            .select(_GEN_REQUEST_COLUMNS)
            .eq("id", str(generation_id))
            .eq("user_id", str(user_id))
            .limit(1)
            .execute()
        )
        rows = resp.data if isinstance(resp.data, list) else []
        if not rows or not isinstance(rows[0], dict):
            return None
        return DesignGenerationRequestRecord.model_validate(rows[0])

    async def get_project_admin(self, *, user_id: UUID, project_id: UUID) -> ProjectResponse | None:
        client = await self._get_admin_client()
        resp = await (
            client.table("projects")
            .select("id, user_id, title, description, status, created_at, updated_at")
            .eq("id", str(project_id))
            .eq("user_id", str(user_id))
            .limit(1)
            .execute()
        )
        rows = resp.data if isinstance(resp.data, list) else []
        if not rows or not isinstance(rows[0], dict):
            return None
        return ProjectResponse.model_validate(rows[0])

    async def get_room_admin(self, *, project_id: UUID, room_id: UUID) -> RoomResponse | None:
        client = await self._get_admin_client()
        resp = await (
            client.table("rooms")
            .select(
                "id, project_id, name, room_type, original_image_path, preferred_style_id, "
                "budget_min, budget_max, currency, design_notes, created_at, updated_at"
            )
            .eq("id", str(room_id))
            .eq("project_id", str(project_id))
            .limit(1)
            .execute()
        )
        rows = resp.data if isinstance(resp.data, list) else []
        if not rows or not isinstance(rows[0], dict):
            return None
        return _normalize_room_budget(rows[0])

    async def get_room_image_version_admin(
        self,
        *,
        user_id: UUID,
        version_id: UUID,
    ) -> RoomImageVersionRecord | None:
        client = await self._get_admin_client()
        resp = await (
            client.table("room_image_versions")
            .select(_RIV_COLUMNS)
            .eq("id", str(version_id))
            .eq("user_id", str(user_id))
            .limit(1)
            .execute()
        )
        rows = resp.data if isinstance(resp.data, list) else []
        if not rows or not isinstance(rows[0], dict):
            return None
        return RoomImageVersionRecord.model_validate(rows[0])

    async def list_room_analyses_for_version_admin(
        self,
        *,
        user_id: UUID,
        room_image_version_id: UUID,
    ) -> list[RoomAnalysisRecord]:
        client = await self._get_admin_client()
        resp = await (
            client.table("room_analyses")
            .select(_RA_COLUMNS)
            .eq("user_id", str(user_id))
            .eq("room_image_version_id", str(room_image_version_id))
            .order("created_at", desc=True)
            .limit(10)
            .execute()
        )
        rows = resp.data if isinstance(resp.data, list) else []
        return [RoomAnalysisRecord.model_validate(r) for r in rows if isinstance(r, dict)]

    # ------------------------------------------------------------------
    # Trusted service_role RPCs
    # ------------------------------------------------------------------
    async def create_generation_submission_atomic(
        self,
        *,
        user_id: UUID,
        project_id: UUID,
        room_id: UUID,
        room_image_version_id: UUID,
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
        idempotency_key: str,
        request_fingerprint: str,
        consent_policy_version: str,
        max_pending_per_user: int,
        enforce_spending_ceiling: bool,
        estimated_total_cost_usd: Decimal,
        is_simulated: bool,
    ) -> dict[str, Any]:
        return await self._run_rpc(
            rpc_name="create_generation_submission_atomic",
            params={
                "p_user_id": str(user_id),
                "p_project_id": str(project_id),
                "p_room_id": str(room_id),
                "p_room_image_version_id": str(room_image_version_id),
                "p_interior_style_id": str(interior_style_id) if interior_style_id else None,
                "p_provider": provider,
                "p_model": model,
                "p_preference_snapshot": preference_snapshot,
                "p_design_plan_snapshot": design_plan_snapshot,
                "p_prompt_template_version": prompt_template_version,
                "p_style_definition_version": style_definition_version,
                "p_prompt_package_schema_version": prompt_package_schema_version,
                "p_generation_policy_version": generation_policy_version,
                "p_prompt_fingerprint": prompt_fingerprint,
                "p_idempotency_key": idempotency_key,
                "p_request_fingerprint": request_fingerprint,
                "p_consent_policy_version": consent_policy_version,
                "p_max_pending_per_user": max_pending_per_user,
                "p_enforce_spending_ceiling": enforce_spending_ceiling,
                "p_estimated_total_cost_usd": str(estimated_total_cost_usd),
                "p_is_simulated": is_simulated,
            },
        )

    async def advance_workflow_stage(
        self,
        *,
        job_id: UUID,
        lease_token: UUID,
        generation_id: UUID,
        stage: WorkflowStage,
        progress: int | None,
        extend_lease_seconds: int,
        compatible_analysis_id: UUID | None = None,
    ) -> tuple[str, bool]:
        data = await self._run_rpc(
            rpc_name="advance_generation_workflow_stage",
            params={
                "p_job_id": str(job_id),
                "p_lease_token": str(lease_token),
                "p_generation_id": str(generation_id),
                "p_stage": stage,
                "p_progress": progress,
                "p_extend_lease_seconds": extend_lease_seconds,
                "p_compatible_analysis_id": str(compatible_analysis_id) if compatible_analysis_id else None,
            },
        )
        return str(data.get("outcome") or "stale_lease"), bool(data.get("cancel_requested", False))

    async def finalize_workflow(
        self,
        *,
        job_id: UUID,
        lease_token: UUID,
        generation_id: UUID,
        current_stage: WorkflowStage,
        design_availability: DesignAvailability,
        available_design_ids: list[UUID] | None = None,
        outcome_uncertain: bool = False,
        normalized_error_code: str | None = None,
        user_safe_error_message: str | None = None,
    ) -> str:
        data = await self._run_rpc(
            rpc_name="finalize_generation_workflow",
            params={
                "p_job_id": str(job_id),
                "p_lease_token": str(lease_token),
                "p_generation_id": str(generation_id),
                "p_current_stage": current_stage,
                "p_design_availability": design_availability,
                "p_available_design_ids": [str(x) for x in (available_design_ids or [])],
                "p_outcome_uncertain": outcome_uncertain,
                "p_normalized_error_code": normalized_error_code,
                "p_user_safe_error_message": user_safe_error_message,
            },
        )
        return str(data.get("outcome") or "stale_lease")

    async def reserve_provider_operation(
        self,
        *,
        user_id: UUID,
        generation_request_id: UUID,
        operation_id: UUID,
        attempt_number: int,
        operation_type: Literal["room_analysis", "image_generation", "geometry_evaluation"],
        provider: str,
        model: str,
        authorized_max_cost_usd: Decimal,
        enforce_ceiling: bool,
        is_simulated: bool,
    ) -> dict[str, Any]:
        return await self._run_rpc(
            rpc_name="reserve_ai_provider_operation",
            params={
                "p_user_id": str(user_id),
                "p_generation_request_id": str(generation_request_id),
                "p_operation_id": str(operation_id),
                "p_attempt_number": attempt_number,
                "p_operation_type": operation_type,
                "p_provider": provider,
                "p_model": model,
                "p_authorized_max_cost_usd": str(authorized_max_cost_usd),
                "p_enforce_ceiling": enforce_ceiling,
                "p_is_simulated": is_simulated,
            },
        )

    async def mark_provider_operation_submitted(
        self,
        *,
        operation_id: UUID,
        attempt_number: int,
    ) -> dict[str, Any]:
        return await self._run_rpc(
            rpc_name="mark_ai_provider_operation_submitted",
            params={
                "p_operation_id": str(operation_id),
                "p_attempt_number": attempt_number,
            },
        )

    async def finalize_provider_operation(
        self,
        *,
        operation_id: UUID,
        attempt_number: int,
        submission_state: Literal[
            "succeeded",
            "failed_definitive",
            "outcome_uncertain",
            "cancelled_before_submit",
        ],
        provider_request_id: str | None = None,
        estimated_cost_usd: Decimal | None = None,
        actual_cost_usd: Decimal | None = None,
        error_code: str | None = None,
        release_ceiling_on_cancel_or_fail: bool = False,
    ) -> dict[str, Any]:
        return await self._run_rpc(
            rpc_name="finalize_ai_provider_operation",
            params={
                "p_operation_id": str(operation_id),
                "p_attempt_number": attempt_number,
                "p_submission_state": submission_state,
                "p_provider_request_id": provider_request_id,
                "p_estimated_cost_usd": str(estimated_cost_usd) if estimated_cost_usd is not None else None,
                "p_actual_cost_usd": str(actual_cost_usd) if actual_cost_usd is not None else None,
                "p_error_code": error_code,
                "p_release_ceiling_on_cancel_or_fail": release_ceiling_on_cancel_or_fail,
            },
        )

    async def list_variations_for_generation_user(
        self,
        *,
        user_id: UUID,
        generation_id: UUID,
    ) -> list[DesignGenerationVariationRecord]:
        client = self._require_user_client()
        try:
            resp = await (
                client.table("design_generation_variations")
                .select(_VARIATION_COLUMNS)
                .eq("user_id", str(user_id))
                .eq("generation_request_id", str(generation_id))
                .order("variation_index", desc=False)
                .execute()
            )
        except PostgrestAPIError as exc:
            _raise_for_postgrest(exc, operation="list_variations_for_generation_user")
        except (httpx.TimeoutException, httpx.RequestError) as exc:
            raise DatabaseServiceUnavailableError() from exc
        rows = resp.data if isinstance(resp.data, list) else []
        return [DesignGenerationVariationRecord.model_validate(r) for r in rows if isinstance(r, dict)]

    async def list_variations_for_generation_admin(
        self,
        *,
        user_id: UUID,
        generation_id: UUID,
    ) -> list[DesignGenerationVariationRecord]:
        client = await self._get_admin_client()
        try:
            resp = await (
                client.table("design_generation_variations")
                .select(_VARIATION_COLUMNS)
                .eq("user_id", str(user_id))
                .eq("generation_request_id", str(generation_id))
                .order("variation_index", desc=False)
                .execute()
            )
        except PostgrestAPIError as exc:
            _raise_for_postgrest(exc, operation="list_variations_for_generation_admin")
        except (httpx.TimeoutException, httpx.RequestError) as exc:
            raise DatabaseServiceUnavailableError() from exc
        rows = resp.data if isinstance(resp.data, list) else []
        return [DesignGenerationVariationRecord.model_validate(r) for r in rows if isinstance(r, dict)]

    async def create_variation_generation_submission_atomic(
        self,
        *,
        user_id: UUID,
        project_id: UUID,
        room_id: UUID,
        room_image_version_id: UUID,
        interior_style_id: UUID | None,
        variation_mode: str,
        requested_output_count: int,
        variations: list[dict[str, Any]],
        provider: str,
        model: str,
        preference_snapshot: dict[str, Any],
        design_plan_snapshot: dict[str, Any],
        prompt_template_version: str,
        style_definition_version: str,
        prompt_package_schema_version: str,
        generation_policy_version: str,
        prompt_fingerprint: str,
        idempotency_key: str,
        request_fingerprint: str,
        consent_policy_version: str,
        max_pending_per_user: int,
        enforce_spending_ceiling: bool,
        estimated_total_cost_usd: Decimal,
        planned_billable_ops: int,
        is_simulated: bool,
    ) -> dict[str, Any]:
        return await self._run_rpc(
            rpc_name="create_variation_generation_submission_atomic",
            params={
                "p_user_id": str(user_id),
                "p_project_id": str(project_id),
                "p_room_id": str(room_id),
                "p_room_image_version_id": str(room_image_version_id),
                "p_interior_style_id": str(interior_style_id) if interior_style_id else None,
                "p_variation_mode": variation_mode,
                "p_requested_output_count": requested_output_count,
                "p_variations": variations,
                "p_provider": provider,
                "p_model": model,
                "p_preference_snapshot": preference_snapshot,
                "p_design_plan_snapshot": design_plan_snapshot,
                "p_prompt_template_version": prompt_template_version,
                "p_style_definition_version": style_definition_version,
                "p_prompt_package_schema_version": prompt_package_schema_version,
                "p_generation_policy_version": generation_policy_version,
                "p_prompt_fingerprint": prompt_fingerprint,
                "p_idempotency_key": idempotency_key,
                "p_request_fingerprint": request_fingerprint,
                "p_consent_policy_version": consent_policy_version,
                "p_max_pending_per_user": max_pending_per_user,
                "p_enforce_spending_ceiling": enforce_spending_ceiling,
                "p_estimated_total_cost_usd": str(estimated_total_cost_usd),
                "p_planned_billable_ops": planned_billable_ops,
                "p_is_simulated": is_simulated,
            },
        )

    async def update_variation_state(
        self,
        *,
        job_id: UUID,
        lease_token: UUID,
        variation_id: UUID,
        execution_status: VariationExecutionStatus,
        current_stage: WorkflowStage,
        progress: int | None = None,
        geometry_validation_status: str | None = None,
        design_availability: DesignAvailability | None = None,
        design_id: UUID | None = None,
        provider_operation_id: UUID | None = None,
        prompt_fingerprint: str | None = None,
        design_plan_snapshot: dict[str, Any] | None = None,
        outcome_uncertain: bool | None = None,
        error_code: str | None = None,
        user_safe_error_message: str | None = None,
    ) -> tuple[str, bool]:
        data = await self._run_rpc(
            rpc_name="update_generation_variation_state",
            params={
                "p_job_id": str(job_id),
                "p_lease_token": str(lease_token),
                "p_variation_id": str(variation_id),
                "p_execution_status": execution_status,
                "p_current_stage": current_stage,
                "p_progress": progress,
                "p_geometry_validation_status": geometry_validation_status,
                "p_design_availability": design_availability,
                "p_design_id": str(design_id) if design_id else None,
                "p_provider_operation_id": str(provider_operation_id) if provider_operation_id else None,
                "p_prompt_fingerprint": prompt_fingerprint,
                "p_design_plan_snapshot": design_plan_snapshot,
                "p_outcome_uncertain": outcome_uncertain,
                "p_error_code": error_code,
                "p_user_safe_error_message": user_safe_error_message,
            },
        )
        return str(data.get("outcome") or "stale_lease"), bool(data.get("cancel_requested", False))

    async def reserve_variation_provider_operation(
        self,
        *,
        user_id: UUID,
        generation_request_id: UUID,
        variation_id: UUID | None,
        variation_index: int,
        operation_id: UUID,
        attempt_number: int,
        operation_type: Literal["room_analysis", "image_generation", "geometry_evaluation"],
        provider: str,
        model: str,
        authorized_max_cost_usd: Decimal,
        enforce_ceiling: bool,
        is_simulated: bool,
    ) -> dict[str, Any]:
        return await self._run_rpc(
            rpc_name="reserve_ai_variation_provider_operation",
            params={
                "p_user_id": str(user_id),
                "p_generation_request_id": str(generation_request_id),
                "p_variation_id": str(variation_id) if variation_id else None,
                "p_variation_index": variation_index,
                "p_operation_id": str(operation_id),
                "p_attempt_number": attempt_number,
                "p_operation_type": operation_type,
                "p_provider": provider,
                "p_model": model,
                "p_authorized_max_cost_usd": str(authorized_max_cost_usd),
                "p_enforce_ceiling": enforce_ceiling,
                "p_is_simulated": is_simulated,
            },
        )

    async def finalize_variation_group_workflow(
        self,
        *,
        job_id: UUID,
        lease_token: UUID,
        generation_id: UUID,
        current_stage: WorkflowStage,
        group_status: GroupExecutionStatus,
        design_availability: DesignAvailability,
        available_design_ids: list[UUID] | None = None,
        outcome_uncertain: bool = False,
        normalized_error_code: str | None = None,
        user_safe_error_message: str | None = None,
    ) -> str:
        data = await self._run_rpc(
            rpc_name="finalize_variation_group_workflow",
            params={
                "p_job_id": str(job_id),
                "p_lease_token": str(lease_token),
                "p_generation_id": str(generation_id),
                "p_current_stage": current_stage,
                "p_group_status": group_status,
                "p_design_availability": design_availability,
                "p_available_design_ids": [str(x) for x in (available_design_ids or [])],
                "p_outcome_uncertain": outcome_uncertain,
                "p_normalized_error_code": normalized_error_code,
                "p_user_safe_error_message": user_safe_error_message,
            },
        )
        return str(data.get("outcome") or "stale_lease")

    async def sync_cancelled_generation_variations(
        self,
        *,
        generation_id: UUID,
        user_id: UUID,
    ) -> dict[str, Any]:
        return await self._run_rpc(
            rpc_name="sync_cancelled_generation_variations",
            params={
                "p_generation_id": str(generation_id),
                "p_user_id": str(user_id),
            },
        )

    async def find_undispatched_generation_jobs(
        self,
        *,
        older_than_seconds: int = 30,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        data = await self._run_rpc(
            rpc_name="find_undispatched_generation_jobs",
            params={
                "p_older_than_seconds": older_than_seconds,
                "p_limit": limit,
            },
        )
        jobs = data.get("jobs")
        return [j for j in jobs if isinstance(j, dict)] if isinstance(jobs, list) else []
