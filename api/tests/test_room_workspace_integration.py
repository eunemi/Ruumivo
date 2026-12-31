"""Offline end-to-end Design-to-Shop integration tests (Scenarios A-F).

Uses deterministic in-memory providers implementing `RoomWorkspaceDataProvider`.
Zero paid AI requests; zero unverified live DB/Storage claims.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from decimal import Decimal
import time
import unittest
from uuid import UUID, uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.v1.router import api_v1_router
from app.core.config import get_settings
from app.core.errors import AppError, register_exception_handlers
from app.dependencies.auth import get_current_user
from app.schemas.auth import AuthenticatedUser
from app.schemas.room_workspace import (
    WorkspaceActiveJobSummary,
    WorkspaceBudgetSummary,
    WorkspaceCustomizationSummary,
    WorkspaceDesignSummary,
    WorkspaceFurnitureDiscoverySummary,
    WorkspaceRoomSummary,
    WorkspaceShoppingSummary,
    WorkspaceSourceImageSummary,
    WorkspaceWishlistSummary,
)
from app.services.room_workspace import RoomWorkspaceIntegrationService


class _FakeProvider:
    def __init__(
        self,
        *,
        owner_id: UUID,
        project_id: UUID,
        room_id: UUID,
        has_image: bool = True,
        design: WorkspaceDesignSummary | None = None,
        customization: WorkspaceCustomizationSummary | None = None,
        discovery: WorkspaceFurnitureDiscoverySummary | None = None,
        budget: WorkspaceBudgetSummary | None = None,
        wishlist: WorkspaceWishlistSummary | None = None,
        shopping: WorkspaceShoppingSummary | None = None,
        jobs: list[WorkspaceActiveJobSummary] | None = None,
        fail_modules: set[str] | None = None,
    ) -> None:
        self.owner_id = owner_id
        self.project_id = project_id
        self.room_id = room_id
        self.has_image = has_image
        self.now = datetime.now(UTC)
        self.design = design
        self.customization = customization
        self.discovery = discovery
        self.budget = budget
        self.wishlist = wishlist
        self.shopping = shopping
        self.jobs = jobs or []
        self.fail_modules = fail_modules or set()

    def _maybe_fail(self, name: str) -> None:
        if name in self.fail_modules:
            raise RuntimeError(f"Simulated {name} outage")

    async def get_room(self, *, user_id: UUID, project_id: UUID, room_id: UUID) -> WorkspaceRoomSummary | None:
        if user_id != self.owner_id or project_id != self.project_id or room_id != self.room_id:
            return None
        return WorkspaceRoomSummary(
            project_id=project_id,
            project_title="Home Makeover",
            project_status="active",
            room_id=room_id,
            room_name="Living Room",
            room_type="living_room",
            preferred_style_id=uuid4(),
            preferred_style_name="Japandi",
            budget_min=Decimal("40000.00"),
            budget_max=Decimal("100000.00"),
            currency="INR",
            has_design_notes=True,
            updated_at=self.now,
        )

    async def get_source_image(self, **_: object) -> WorkspaceSourceImageSummary:
        self._maybe_fail("source_image")
        return WorkspaceSourceImageSummary(
            has_image=self.has_image,
            version_id=uuid4() if self.has_image else None,
            uploaded_at=self.now if self.has_image else None,
            availability_status="available" if self.has_image else "missing",
        )

    async def get_design_summary(self, **_: object) -> WorkspaceDesignSummary:
        self._maybe_fail("ai_designer")
        return self.design or WorkspaceDesignSummary(
            total_generations=0, available_design_count=0, has_variations=False
        )

    async def get_customization_summary(self, **_: object) -> WorkspaceCustomizationSummary:
        self._maybe_fail("customization")
        return self.customization or WorkspaceCustomizationSummary(session_count=0, revision_count=0)

    async def get_furniture_discovery_summary(self, **_: object) -> WorkspaceFurnitureDiscoverySummary:
        self._maybe_fail("furniture_discovery")
        return self.discovery or WorkspaceFurnitureDiscoverySummary(
            recognized_object_count=0, matched_object_count=0, outdated_association_count=0
        )

    async def get_budget_summary(self, **_: object) -> WorkspaceBudgetSummary:
        self._maybe_fail("budget_planner")
        return self.budget or WorkspaceBudgetSummary(has_budget_plan=False, item_count=0)

    async def get_wishlist_summary(self, **_: object) -> WorkspaceWishlistSummary:
        self._maybe_fail("wishlist")
        return self.wishlist or WorkspaceWishlistSummary(
            wishlist_count=0, total_saved_items=0, room_linked_items=0
        )

    async def get_shopping_summary(self, **_: object) -> WorkspaceShoppingSummary:
        self._maybe_fail("shopping_list")
        return self.shopping or WorkspaceShoppingSummary(
            has_shopping_list=False, total_items=0, planned_quantity=0,
            purchased_quantity=0, remaining_quantity=0, outdated_offer_count=0,
        )

    async def list_active_jobs(self, *, limit: int, **_: object) -> list[WorkspaceActiveJobSummary]:
        self._maybe_fail("active_jobs")
        return self.jobs[:limit]


def _make_app(svc: RoomWorkspaceIntegrationService | None, user_id: UUID | None) -> FastAPI:
    app = FastAPI()
    register_exception_handlers(app, get_settings())
    app.include_router(api_v1_router, prefix="/api/v1")
    app.state.room_workspace_backend = svc
    if user_id is not None:
        async def _fake_user() -> AuthenticatedUser:
            return AuthenticatedUser(user_id=user_id, email="user@ruumivo.example", role="authenticated")
        app.dependency_overrides[get_current_user] = _fake_user
    return app


class TestDesignToShopIntegration(unittest.TestCase):
    def test_scenario_a_complete_journey_and_honest_part1412_gap(self) -> None:
        owner, proj, room, design_id, rev_id, budget_id, list_id = (uuid4() for _ in range(7))
        provider = _FakeProvider(
            owner_id=owner,
            project_id=proj,
            room_id=room,
            design=WorkspaceDesignSummary(
                total_generations=2,
                available_design_count=2,
                latest_design_id=design_id,
                selected_design_id=design_id,
                selected_design_status="available",
                has_variations=True,
            ),
            customization=WorkspaceCustomizationSummary(
                session_count=1,
                active_session_id=uuid4(),
                current_revision_id=rev_id,
                current_revision_number=2,
                revision_count=2,
                can_undo=True,
                can_redo=False,
            ),
            discovery=WorkspaceFurnitureDiscoverySummary(
                recognition_status="completed",
                source_revision_id=rev_id,
                recognized_object_count=4,
                matched_object_count=3,
                selected_revision_matches_current=True,
                outdated_association_count=0,
            ),
            budget=WorkspaceBudgetSummary(
                has_budget_plan=True,
                budget_plan_id=budget_id,
                currency="INR",
                total_budget=Decimal("80000.00"),
                contingency_amount=Decimal("8000.00"),
                projected_total_expenditure=Decimal("52000.00"),
                confirmed_actual_expenditure=Decimal("12000.00"),
                remaining_budget=Decimal("28000.00"),
                item_count=3,
                over_budget=False,
            ),
            wishlist=WorkspaceWishlistSummary(wishlist_count=2, total_saved_items=5, room_linked_items=2),
            shopping=WorkspaceShoppingSummary(
                has_shopping_list=True,
                shopping_list_id=list_id,
                currency="INR",
                total_items=3,
                planned_quantity=4,
                purchased_quantity=1,
                remaining_quantity=3,
                completion_percentage=Decimal("25.00"),
                projected_remaining_cost=Decimal("40000.00"),
                confirmed_actual_spend=Decimal("12000.00"),
                linked_to_budget_plan=True,
                outdated_offer_count=0,
            ),
        )
        svc = RoomWorkspaceIntegrationService(provider)
        t0 = time.perf_counter()
        summary = asyncio.run(svc.get_workspace_summary(user_id=owner, project_id=proj, room_id=room))
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        print(f"PART1413_WORKSPACE_SUMMARY_MS={elapsed_ms:.2f}")

        self.assertFalse(summary.paid_ai_triggered)
        self.assertEqual(len(summary.journey_steps), 18)
        self.assertEqual(summary.module_availability["export_sharing"].state, "not_implemented")
        export_step = next(s for s in summary.journey_steps if s.id == "export_share_plan")
        self.assertEqual(export_step.status, "not_implemented")
        export_action = next(a for a in summary.available_actions if a.id == "export_furnishing_plan")
        self.assertFalse(export_action.enabled)
        self.assertFalse(summary.customization_summary.stale_selection_warning)  # type: ignore[union-attr]
        self.assertTrue(summary.furniture_discovery_summary.selected_revision_matches_current)  # type: ignore[union-attr]
        self.assertTrue(summary.shopping_summary.linked_to_budget_plan)  # type: ignore[union-attr]

    def test_scenario_b_revision_change_warns_without_deleting_downstream_records(self) -> None:
        owner, proj, room, rev_old, rev_new = (uuid4() for _ in range(5))
        provider = _FakeProvider(
            owner_id=owner,
            project_id=proj,
            room_id=room,
            customization=WorkspaceCustomizationSummary(
                session_count=1,
                active_session_id=uuid4(),
                current_revision_id=rev_old,
                current_revision_number=1,
                revision_count=3,
                can_undo=False,
                can_redo=True,
            ),
            discovery=WorkspaceFurnitureDiscoverySummary(
                recognition_status="completed",
                source_revision_id=rev_new,
                recognized_object_count=3,
                matched_object_count=2,
                outdated_association_count=0,
            ),
            budget=WorkspaceBudgetSummary(has_budget_plan=True, budget_plan_id=uuid4(), item_count=2),
            wishlist=WorkspaceWishlistSummary(wishlist_count=1, total_saved_items=4, room_linked_items=1),
            shopping=WorkspaceShoppingSummary(
                has_shopping_list=True,
                shopping_list_id=uuid4(),
                total_items=2,
                planned_quantity=2,
                purchased_quantity=1,
                remaining_quantity=1,
                linked_to_budget_plan=True,
                outdated_offer_count=0,
            ),
        )
        svc = RoomWorkspaceIntegrationService(provider)
        summary = asyncio.run(svc.get_workspace_summary(user_id=owner, project_id=proj, room_id=room))
        self.assertTrue(summary.customization_summary.stale_selection_warning)  # type: ignore[union-attr]
        self.assertFalse(summary.furniture_discovery_summary.selected_revision_matches_current)  # type: ignore[union-attr]
        self.assertEqual(summary.furniture_discovery_summary.outdated_association_count, 3)  # type: ignore[union-attr]
        # Downstream wishlist, budget, and shopping records preserved intact.
        self.assertEqual(summary.wishlist_summary.total_saved_items, 4)  # type: ignore[union-attr]
        self.assertTrue(summary.budget_summary.has_budget_plan)  # type: ignore[union-attr]
        self.assertEqual(summary.shopping_summary.purchased_quantity, 1)  # type: ignore[union-attr]

    def test_scenario_c_and_d_budget_linkage_and_outdated_catalogue_offers(self) -> None:
        owner, proj, room = uuid4(), uuid4(), uuid4()
        provider = _FakeProvider(
            owner_id=owner,
            project_id=proj,
            room_id=room,
            has_image=False,  # Optional steps skipped!
            budget=WorkspaceBudgetSummary(
                has_budget_plan=True,
                budget_plan_id=uuid4(),
                currency="INR",
                total_budget=Decimal("50000.00"),
                projected_total_expenditure=Decimal("30000.00"),
                confirmed_actual_expenditure=Decimal("10000.00"),
                remaining_budget=Decimal("20000.00"),
                item_count=2,
                has_unknown_prices=True,
            ),
            shopping=WorkspaceShoppingSummary(
                has_shopping_list=True,
                shopping_list_id=uuid4(),
                currency="INR",
                total_items=2,
                planned_quantity=4,
                purchased_quantity=1,
                remaining_quantity=3,
                completion_percentage=Decimal("25.00"),
                projected_remaining_cost=Decimal("20000.00"),
                confirmed_actual_spend=Decimal("10000.00"),
                linked_to_budget_plan=True,
                outdated_offer_count=2,
            ),
        )
        svc = RoomWorkspaceIntegrationService(provider)
        summary = asyncio.run(svc.get_workspace_summary(user_id=owner, project_id=proj, room_id=room))
        self.assertEqual(summary.source_image.availability_status, "missing")  # type: ignore[union-attr]
        self.assertTrue(summary.budget_summary.has_unknown_prices)  # type: ignore[union-attr]
        self.assertEqual(summary.shopping_summary.outdated_offer_count, 2)  # type: ignore[union-attr]
        # Users may budget and shop without uploading a photo or generating AI designs.
        self.assertEqual(next(s for s in summary.journey_steps if s.id == "configure_budget").status, "completed")
        self.assertEqual(next(s for s in summary.journey_steps if s.id == "build_shopping_list").status, "completed")
        self.assertEqual(next(s for s in summary.journey_steps if s.id == "upload_photo").status, "available")

    def test_scenario_e_authorization_and_no_store_headers(self) -> None:
        owner, other, proj, room = uuid4(), uuid4(), uuid4(), uuid4()
        provider = _FakeProvider(owner_id=owner, project_id=proj, room_id=room)
        svc = RoomWorkspaceIntegrationService(provider)

        # Cross-user returns 404.
        with self.assertRaises(AppError) as ctx:
            asyncio.run(svc.get_workspace_summary(user_id=other, project_id=proj, room_id=room))
        self.assertEqual(ctx.exception.status_code, 404)

        # HTTP check: 200 with private, no-store for owner, 404 for other user, 503 unwired.
        ok_client = TestClient(_make_app(svc, owner))
        r_ok = ok_client.get(f"/api/v1/projects/{proj}/rooms/{room}/workspace-summary")
        self.assertEqual(r_ok.status_code, 200)
        self.assertEqual(r_ok.headers.get("cache-control"), "private, no-store")
        self.assertNotIn("original_image_path", r_ok.text)

        other_client = TestClient(_make_app(svc, other))
        r_other = other_client.get(f"/api/v1/projects/{proj}/rooms/{room}/workspace-summary")
        self.assertEqual(r_other.status_code, 404)

        unwired_client = TestClient(_make_app(None, owner))
        r_503 = unwired_client.get(f"/api/v1/projects/{proj}/rooms/{room}/workspace-summary")
        self.assertEqual(r_503.status_code, 503)

    def test_scenario_f_partial_module_failure_isolates_degradation(self) -> None:
        owner, proj, room = uuid4(), uuid4(), uuid4()
        provider = _FakeProvider(
            owner_id=owner,
            project_id=proj,
            room_id=room,
            fail_modules={"budget_planner", "shopping_list"},
            jobs=[
                WorkspaceActiveJobSummary(
                    job_id=uuid4(),
                    job_type="design_generation",
                    status="queued",
                    created_at=datetime.now(UTC),
                    updated_at=datetime.now(UTC),
                )
            ],
        )
        svc = RoomWorkspaceIntegrationService(provider)
        summary = asyncio.run(svc.get_workspace_summary(user_id=owner, project_id=proj, room_id=room))
        self.assertIsNone(summary.budget_summary)
        self.assertIsNone(summary.shopping_summary)
        self.assertEqual(summary.module_availability["budget_planner"].state, "error")
        self.assertEqual(summary.module_availability["shopping_list"].state, "error")
        # Error messages must not leak internal exception strings.
        self.assertNotIn("RuntimeError", summary.module_availability["budget_planner"].message)
        self.assertNotIn("Simulated", summary.module_availability["budget_planner"].message)
        # Healthy sections still succeed!
        self.assertIsNotNone(summary.source_image)
        self.assertIsNotNone(summary.wishlist_summary)
        self.assertEqual(len(summary.active_jobs), 1)
