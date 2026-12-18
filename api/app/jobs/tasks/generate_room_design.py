"""Registered internal RQ task executing the durable AI room design workflow."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from app.jobs.lifecycle import PermanentTaskError
from app.jobs.tasks.diagnostic import JobExecutionContext

_ALLOWED_PAYLOAD_KEYS = frozenset({"generation_id", "room_image_version_id"})


def validate_generate_room_design_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Accepts strictly durable UUID identifiers — zero images, tokens, URLs, or prompts."""
    unexpected = set(payload.keys()) - _ALLOWED_PAYLOAD_KEYS
    if unexpected:
        raise ValueError(f"Unsupported generation task payload keys: {sorted(unexpected)}")

    raw_gen_id = payload.get("generation_id")
    raw_ver_id = payload.get("room_image_version_id")
    if not isinstance(raw_gen_id, str) or not isinstance(raw_ver_id, str):
        raise ValueError("generation_id and room_image_version_id UUID strings are required.")
    try:
        gen_uuid = UUID(raw_gen_id)
        ver_uuid = UUID(raw_ver_id)
    except ValueError as exc:
        raise ValueError("generation_id and room_image_version_id must be valid UUIDs.") from exc
    return {
        "generation_id": str(gen_uuid),
        "room_image_version_id": str(ver_uuid),
    }


def run_generate_room_design_task(
    payload: dict[str, Any],
    ctx: JobExecutionContext,
) -> dict[str, Any]:
    """Executes one lease-fenced generation workflow attempt using worker service_role access."""
    try:
        validated = validate_generate_room_design_payload(payload)
    except ValueError as exc:
        raise PermanentTaskError(code="GENERATION_NOT_ALLOWED", message=str(exc)) from exc

    settings = getattr(ctx, "settings", None)
    lease_token = getattr(ctx, "lease_token", None)
    run_coro = getattr(ctx, "run_coroutine", None)
    if settings is None or lease_token is None or run_coro is None:
        raise PermanentTaskError(
            code="AI_DISABLED",
            message="Worker execution context does not provide AI orchestration runtime bindings.",
        )

    generation_id = UUID(validated["generation_id"])
    orchestrator_override = getattr(ctx, "orchestrator_override", None)
    if orchestrator_override is not None:
        return run_coro(
            orchestrator_override.execute_workflow(
                job_id=ctx.job_id,
                lease_token=lease_token,
                user_id=ctx.user_id,
                generation_id=generation_id,
                attempt_count=ctx.attempt_count,
            )
        )

    async def _run_with_clients() -> dict[str, Any]:
        # Lazy imports keep FastAPI/RQ dispatcher decoupled from heavy AI/imaging modules.
        from app.ai.orchestration.service import GenerationWorkflowOrchestrator
        from app.ai.orchestration.workflow import AIWorkflowRepository
        from app.ai.registry import AIProviderRegistry
        from app.integrations.generated_design_storage import GeneratedDesignStorageGateway
        from app.integrations.storage import RoomImageStorageGateway
        from app.integrations.supabase import create_supabase_http_client
        from app.repositories.ai_persistence import AIPersistenceRepository
        from app.services.design_persistence import DesignPersistenceService

        http_client = create_supabase_http_client(settings)
        sim_mode = "succeed" if (settings.ai_allow_simulated_workflows and settings.ai_test_adapters_enabled and not settings.is_production) else None
        registry = AIProviderRegistry(settings, test_simulation_mode=sim_mode)
        try:
            wf_repo = AIWorkflowRepository(settings=settings, http_client=http_client)
            persistence_repo = AIPersistenceRepository(settings=settings, http_client=http_client)
            design_storage = GeneratedDesignStorageGateway(settings=settings, http_client=http_client)
            room_storage = RoomImageStorageGateway(settings=settings, http_client=http_client)
            persistence_service = DesignPersistenceService(
                settings=settings,
                repository=persistence_repo,
                storage=design_storage,
            )
            orchestrator = GenerationWorkflowOrchestrator(
                settings=settings,
                workflow_repository=wf_repo,
                persistence_repository=persistence_repo,
                persistence_service=persistence_service,
                image_source=room_storage,
                provider_registry=registry,
            )
            return await orchestrator.execute_workflow(
                job_id=ctx.job_id,
                lease_token=lease_token,
                user_id=ctx.user_id,
                generation_id=generation_id,
                attempt_count=ctx.attempt_count,
            )
        finally:
            await registry.aclose()
            await http_client.aclose()

    return run_coro(_run_with_clients())
