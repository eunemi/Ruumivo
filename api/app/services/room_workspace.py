"""Read-only aggregated service for the Unified Design-to-Shop Room Workspace.

Orchestrates authorized reads from existing module providers without duplicating
authoritative data or business logic. Isolates per-module failures so one degraded
dependency never breaks the whole workspace. Zero paid AI requests.
"""

from __future__ import annotations

from datetime import UTC, datetime
import logging
from typing import Protocol
from uuid import UUID

from fastapi import status

from app.core.errors import AppError
from app.schemas.room_workspace import (
    ModuleAvailabilityState,
    RoomWorkspaceSummaryResponse,
    WorkspaceAction,
    WorkspaceActiveJobSummary,
    WorkspaceBudgetSummary,
    WorkspaceCustomizationSummary,
    WorkspaceDesignSummary,
    WorkspaceFurnitureDiscoverySummary,
    WorkspaceJourneyStep,
    WorkspaceRoomSummary,
    WorkspaceShoppingSummary,
    WorkspaceSourceImageSummary,
    WorkspaceWishlistSummary,
)

logger = logging.getLogger("ruumivo.api.room_workspace")

MAX_ACTIVE_JOBS = 10


class RoomWorkspaceDataProvider(Protocol):
    """Module-level read-only snapshot provider scoped to an authenticated user."""

    async def get_room(
        self, *, user_id: UUID, project_id: UUID, room_id: UUID
    ) -> WorkspaceRoomSummary | None: ...

    async def get_source_image(
        self, *, user_id: UUID, project_id: UUID, room_id: UUID
    ) -> WorkspaceSourceImageSummary: ...

    async def get_design_summary(
        self, *, user_id: UUID, project_id: UUID, room_id: UUID
    ) -> WorkspaceDesignSummary: ...

    async def get_customization_summary(
        self, *, user_id: UUID, project_id: UUID, room_id: UUID, design_id: UUID | None
    ) -> WorkspaceCustomizationSummary: ...

    async def get_furniture_discovery_summary(
        self, *, user_id: UUID, project_id: UUID, room_id: UUID, design_id: UUID | None
    ) -> WorkspaceFurnitureDiscoverySummary: ...

    async def get_budget_summary(
        self, *, user_id: UUID, project_id: UUID, room_id: UUID
    ) -> WorkspaceBudgetSummary: ...

    async def get_wishlist_summary(
        self, *, user_id: UUID, project_id: UUID, room_id: UUID
    ) -> WorkspaceWishlistSummary: ...

    async def get_shopping_summary(
        self, *, user_id: UUID, project_id: UUID, room_id: UUID
    ) -> WorkspaceShoppingSummary: ...

    async def list_active_jobs(
        self, *, user_id: UUID, project_id: UUID, room_id: UUID, limit: int
    ) -> list[WorkspaceActiveJobSummary]: ...


def evaluate_revision_association_safety(
    *,
    customization: WorkspaceCustomizationSummary | None,
    discovery: WorkspaceFurnitureDiscoverySummary | None,
) -> tuple[WorkspaceCustomizationSummary | None, WorkspaceFurnitureDiscoverySummary | None]:
    """Detects revision drift between active design revision and recognition/selection data.

    Never silently transfers coordinates between revisions or deletes downstream records.
    """
    if customization is None or discovery is None:
        return customization, discovery

    cur_rev = customization.current_revision_id
    src_rev = discovery.source_revision_id
    reasons = list(customization.stale_context_reasons)
    stale = customization.stale_selection_warning
    matches_current: bool | None = discovery.selected_revision_matches_current
    outdated = discovery.outdated_association_count

    if cur_rev is not None and src_rev is not None and cur_rev != src_rev:
        stale = True
        matches_current = False
        reason = (
            "Selected design revision changed after furniture recognition ran; "
            "existing coordinates and associations require explicit confirmation before reuse."
        )
        if reason not in reasons:
            reasons.append(reason)
        if outdated == 0 and discovery.recognized_object_count > 0:
            outdated = discovery.recognized_object_count
    elif cur_rev is not None and src_rev is not None and cur_rev == src_rev:
        matches_current = True

    updated_cust = customization.model_copy(
        update={
            "stale_selection_warning": stale,
            "stale_context_reasons": reasons,
        }
    )
    updated_disc = discovery.model_copy(
        update={
            "selected_revision_matches_current": matches_current,
            "outdated_association_count": outdated,
        }
    )
    return updated_cust, updated_disc


class RoomWorkspaceIntegrationService:
    """Aggregates authorized read-only room workspace status across Ruumivo modules."""

    def __init__(
        self,
        provider: RoomWorkspaceDataProvider,
        *,
        ai_generation_enabled: bool = False,
        ai_customization_enabled: bool = False,
    ) -> None:
        self._provider = provider
        self._ai_generation_enabled = ai_generation_enabled
        self._ai_customization_enabled = ai_customization_enabled

    async def get_workspace_summary(
        self,
        *,
        user_id: UUID,
        project_id: UUID,
        room_id: UUID,
    ) -> RoomWorkspaceSummaryResponse:
        room = await self._provider.get_room(
            user_id=user_id, project_id=project_id, room_id=room_id
        )
        if room is None:
            raise AppError(
                status_code=status.HTTP_404_NOT_FOUND,
                code="ROOM_NOT_FOUND",
                message="Room workspace was not found or is inaccessible.",
                headers={"Cache-Control": "private, no-store"},
            )

        availability: dict[str, ModuleAvailabilityState] = {}

        async def _safe_call(key: str, coro: object, disabled_msg: str | None = None):
            try:
                value = await coro  # type: ignore[misc]
                if disabled_msg:
                    availability[key] = ModuleAvailabilityState(
                        state="disabled", message=disabled_msg
                    )
                else:
                    availability[key] = ModuleAvailabilityState(
                        state="ready", message="Connected to authoritative records."
                    )
                return value
            except Exception as exc:
                logger.warning(
                    "Room workspace module read degraded (module=%s, error_type=%s)",
                    key,
                    type(exc).__name__,
                )
                availability[key] = ModuleAvailabilityState(
                    state="error",
                    message="This section is temporarily unavailable. Other workspace sections remain accessible.",
                )
                return None

        source_image: WorkspaceSourceImageSummary | None = await _safe_call(
            "source_image",
            self._provider.get_source_image(
                user_id=user_id, project_id=project_id, room_id=room_id
            ),
        )
        design_summary: WorkspaceDesignSummary | None = await _safe_call(
            "ai_designer",
            self._provider.get_design_summary(
                user_id=user_id, project_id=project_id, room_id=room_id
            ),
            disabled_msg=(
                None
                if self._ai_generation_enabled
                else "AI image generation is disabled pending approved provider authorization and live infrastructure."
            ),
        )

        target_design_id = (
            (design_summary.selected_design_id or design_summary.latest_design_id)
            if design_summary is not None
            else None
        )

        customization_summary: WorkspaceCustomizationSummary | None = await _safe_call(
            "customization",
            self._provider.get_customization_summary(
                user_id=user_id,
                project_id=project_id,
                room_id=room_id,
                design_id=target_design_id,
            ),
            disabled_msg=(
                None
                if self._ai_customization_enabled
                else "Live AI furniture editing stays disabled; revision history and selection inspection remain available."
            ),
        )
        discovery_summary: WorkspaceFurnitureDiscoverySummary | None = await _safe_call(
            "furniture_discovery",
            self._provider.get_furniture_discovery_summary(
                user_id=user_id,
                project_id=project_id,
                room_id=room_id,
                design_id=target_design_id,
            ),
        )
        customization_summary, discovery_summary = evaluate_revision_association_safety(
            customization=customization_summary,
            discovery=discovery_summary,
        )

        budget_summary: WorkspaceBudgetSummary | None = await _safe_call(
            "budget_planner",
            self._provider.get_budget_summary(
                user_id=user_id, project_id=project_id, room_id=room_id
            ),
        )
        wishlist_summary: WorkspaceWishlistSummary | None = await _safe_call(
            "wishlist",
            self._provider.get_wishlist_summary(
                user_id=user_id, project_id=project_id, room_id=room_id
            ),
        )
        shopping_summary: WorkspaceShoppingSummary | None = await _safe_call(
            "shopping_list",
            self._provider.get_shopping_summary(
                user_id=user_id, project_id=project_id, room_id=room_id
            ),
        )

        raw_jobs: list[WorkspaceActiveJobSummary] | None = await _safe_call(
            "active_jobs",
            self._provider.list_active_jobs(
                user_id=user_id,
                project_id=project_id,
                room_id=room_id,
                limit=MAX_ACTIVE_JOBS,
            ),
        )
        active_jobs = (raw_jobs or [])[:MAX_ACTIVE_JOBS]

        availability["price_comparison"] = ModuleAvailabilityState(
            state="ready",
            message="Exact-variant verified-domain comparison is available on product pages and linked shopping items.",
        )
        availability["export_sharing"] = ModuleAvailabilityState(
            state="not_implemented",
            message="Shopping list export and secure sharing (PART 14.12) have not been implemented yet.",
        )

        base_room = f"/projects/{project_id}/rooms/{room_id}"
        designer_href = f"{base_room}/designer"
        design_id = target_design_id
        design_href = f"{base_room}/designs/{design_id}" if design_id else None
        customize_href = (
            f"{base_room}/designs/{design_id}/customize" if design_id else None
        )
        budget_href = f"{base_room}/budget"
        shopping_href = f"{base_room}/shopping-list"

        has_photo = bool(source_image and source_image.has_image)
        has_prefs = bool(
            room.preferred_style_id is not None
            or room.budget_min is not None
            or room.budget_max is not None
        )
        has_gen = bool(design_summary and design_summary.total_generations > 0)
        has_design = bool(
            design_summary and design_summary.available_design_count > 0
        )
        has_variations = bool(design_summary and design_summary.has_variations)
        has_saved_design = bool(design_summary and design_summary.selected_design_id)
        has_cust = bool(customization_summary and customization_summary.session_count > 0)
        has_revisions = bool(
            customization_summary and customization_summary.revision_count > 1
        )
        has_discovery = bool(
            discovery_summary and discovery_summary.recognized_object_count > 0
        )
        has_budget = bool(budget_summary and budget_summary.has_budget_plan)
        has_wishlist = bool(wishlist_summary and wishlist_summary.total_saved_items > 0)
        has_shopping = bool(shopping_summary and shopping_summary.has_shopping_list)
        has_purchases = bool(
            shopping_summary and shopping_summary.purchased_quantity > 0
        )

        journey_steps = [
            WorkspaceJourneyStep(
                id="create_project",
                step_number=1,
                label="Create project",
                optional=False,
                status="completed",
                href="/dashboard",
            ),
            WorkspaceJourneyStep(
                id="select_room",
                step_number=2,
                label="Create or select room",
                optional=False,
                status="completed",
                href=base_room,
            ),
            WorkspaceJourneyStep(
                id="upload_photo",
                step_number=3,
                label="Upload room photograph",
                optional=True,
                status=(
                    "unavailable"
                    if source_image is None
                    else ("completed" if has_photo else "available")
                ),
                href=designer_href,
            ),
            WorkspaceJourneyStep(
                id="configure_preferences",
                step_number=4,
                label="Configure style, preferences, and budget",
                optional=True,
                status="completed" if has_prefs else "available",
                href=designer_href,
            ),
            WorkspaceJourneyStep(
                id="generate_design",
                step_number=5,
                label="Generate AI room design",
                optional=True,
                status=(
                    "unavailable"
                    if design_summary is None
                    else (
                        "completed"
                        if has_design
                        else (
                            "in_progress"
                            if (active_jobs or has_gen)
                            else (
                                "available"
                                if self._ai_generation_enabled
                                else "blocked"
                            )
                        )
                    )
                ),
                href=designer_href,
                reason=(
                    None
                    if self._ai_generation_enabled or has_design
                    else "Production AI generation is disabled pending provider approval."
                ),
            ),
            WorkspaceJourneyStep(
                id="compare_designs",
                step_number=6,
                label="Compare original and generated designs",
                optional=True,
                status="available" if (has_photo and has_design) else "unavailable",
                href=design_href,
            ),
            WorkspaceJourneyStep(
                id="explore_variations",
                step_number=7,
                label="Explore design variations",
                optional=True,
                status="completed" if has_variations else ("available" if has_design else "unavailable"),
                href=designer_href if has_design else None,
            ),
            WorkspaceJourneyStep(
                id="save_design",
                step_number=8,
                label="Save preferred design",
                optional=True,
                status="completed" if has_saved_design else ("available" if has_design else "unavailable"),
                href=design_href,
            ),
            WorkspaceJourneyStep(
                id="customize_furniture",
                step_number=9,
                label="Customize furniture and appearance",
                optional=True,
                status=(
                    "unavailable"
                    if customization_summary is None
                    else ("completed" if has_cust else ("available" if has_design else "unavailable"))
                ),
                href=customize_href,
                reason=(
                    None
                    if self._ai_customization_enabled or has_cust
                    else "Live AI edits remain disabled pending provider approval."
                ),
            ),
            WorkspaceJourneyStep(
                id="navigate_revisions",
                step_number=10,
                label="Navigate design revision history",
                optional=True,
                status="completed" if has_revisions else ("available" if has_cust else "unavailable"),
                href=customize_href,
            ),
            WorkspaceJourneyStep(
                id="discover_furniture",
                step_number=11,
                label="Discover matching catalogue furniture",
                optional=True,
                status="completed" if has_discovery else "available",
                href=design_href or "/furniture/search",
            ),
            WorkspaceJourneyStep(
                id="compare_alternatives",
                step_number=12,
                label="Compare affordable alternatives",
                optional=True,
                status="available" if has_budget else "available",
                href=budget_href if has_budget else "/furniture/search",
            ),
            WorkspaceJourneyStep(
                id="configure_budget",
                step_number=13,
                label="Configure room furnishing budget",
                optional=True,
                status=(
                    "unavailable"
                    if budget_summary is None
                    else ("completed" if has_budget else "available")
                ),
                href=budget_href,
            ),
            WorkspaceJourneyStep(
                id="save_wishlist",
                step_number=14,
                label="Save preferred furniture to wishlist",
                optional=True,
                status=(
                    "unavailable"
                    if wishlist_summary is None
                    else ("completed" if has_wishlist else "available")
                ),
                href="/wishlist",
            ),
            WorkspaceJourneyStep(
                id="build_shopping_list",
                step_number=15,
                label="Build room shopping list",
                optional=True,
                status=(
                    "unavailable"
                    if shopping_summary is None
                    else ("completed" if has_shopping else "available")
                ),
                href=shopping_href,
            ),
            WorkspaceJourneyStep(
                id="compare_retailer_offers",
                step_number=16,
                label="Compare eligible retailer offers",
                optional=True,
                status="available",
                href="/furniture/search",
            ),
            WorkspaceJourneyStep(
                id="track_purchases",
                step_number=17,
                label="Track purchases",
                optional=True,
                status=(
                    "unavailable"
                    if shopping_summary is None
                    else ("completed" if has_purchases else ("available" if has_shopping else "unavailable"))
                ),
                href=shopping_href,
            ),
            WorkspaceJourneyStep(
                id="export_share_plan",
                step_number=18,
                label="Export or securely share furnishing plan",
                optional=True,
                status="not_implemented",
                href=None,
                reason="PART 14.12 (Shopping List Export and Sharing) is not implemented yet.",
            ),
        ]

        is_archived = room.project_status == "archived"
        available_actions = [
            WorkspaceAction(
                id="continue_designing",
                label="View Room History" if is_archived else "Continue designing",
                description="Open the AI Room Designer to upload photos, update preferences, or monitor generations.",
                enabled=True,
                href=designer_href,
                requires_confirmation=not is_archived,
                paid_ai_operation=not is_archived and self._ai_generation_enabled,
            ),
            WorkspaceAction(
                id="view_generated_design",
                label="View generated design",
                description="Open the before/after comparison view for the latest available design.",
                enabled=bool(design_href),
                href=design_href,
                reason=None if design_href else "No available generated design exists for this room yet.",
            ),
            WorkspaceAction(
                id="customize_design",
                label="Customize this design",
                description="Inspect selections, revision history, and customization options.",
                enabled=bool(customize_href),
                href=customize_href,
                reason=None if customize_href else "Generate or select a room design before customizing.",
            ),
            WorkspaceAction(
                id="discover_furniture",
                label="Discover matching furniture",
                description="Browse published catalogue products or matched items without waiting for AI generation.",
                enabled=True,
                href=design_href if has_discovery and design_href else "/furniture/search",
            ),
            WorkspaceAction(
                id="plan_budget",
                label="Plan furnishing budget",
                description="Create or update room allocations, itemized costs, and affordable alternatives.",
                enabled=budget_summary is not None,
                href=budget_href,
                reason=None if budget_summary is not None else "Budget planner is temporarily unavailable.",
            ),
            WorkspaceAction(
                id="build_shopping_list",
                label="Build shopping list",
                description="Organize planned items, linked retailer offers, and partial purchase records.",
                enabled=shopping_summary is not None,
                href=shopping_href,
                reason=None if shopping_summary is not None else "Shopping list is temporarily unavailable.",
            ),
            WorkspaceAction(
                id="compare_retailer_offers",
                label="Compare retailer offers",
                description="Open the public catalogue to compare exact-variant verified-domain offers.",
                enabled=True,
                href="/furniture/search",
            ),
            WorkspaceAction(
                id="export_furnishing_plan",
                label="Export furnishing plan",
                description="Export or share room shopping plans once PART 14.12 is implemented.",
                enabled=False,
                href=None,
                reason="PART 14.12 (Shopping List Export and Sharing) is not implemented in this repository.",
            ),
        ]

        return RoomWorkspaceSummaryResponse(
            room=room,
            source_image=source_image,
            design_summary=design_summary,
            customization_summary=customization_summary,
            furniture_discovery_summary=discovery_summary,
            budget_summary=budget_summary,
            wishlist_summary=wishlist_summary,
            shopping_summary=shopping_summary,
            active_jobs=active_jobs,
            journey_steps=journey_steps,
            available_actions=available_actions,
            module_availability=availability,
            generated_at=datetime.now(UTC),
            paid_ai_triggered=False,
        )
