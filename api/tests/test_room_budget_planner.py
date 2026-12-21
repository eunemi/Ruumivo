"""Offline tests for the Intelligent Room Budget Planner (PART 14.7)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
import unittest
from uuid import UUID, uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api.v1.router import api_v1_router
from app.core.config import get_settings
from app.core.errors import AppError, register_exception_handlers
from app.dependencies.auth import get_current_user
from app.schemas.auth import AuthenticatedUser
from app.schemas.budget import (
    BudgetAllocationInput,
    CreateBudgetItemRequest,
    CreateBudgetPlanRequest,
    UpdateBudgetItemRequest,
    UpdateBudgetPlanRequest,
)
from app.services.budget_planner import (
    BudgetAllocationService,
    CatalogueOfferLookup,
    RoomBudgetService,
    RoomContextRecord,
)


def _fixture():
    svc = RoomBudgetService()
    owner, other, proj, room = uuid4(), uuid4(), uuid4(), uuid4()
    cat_sofa, cat_table, cat_lamp = uuid4(), uuid4(), uuid4()
    prod_id, var_id, off_id, off_usd_id = uuid4(), uuid4(), uuid4(), uuid4()
    rev1, rev2 = uuid4(), uuid4()

    svc.register_room(
        RoomContextRecord(project_id=proj, room_id=room, user_id=owner, room_type="living_room", preferred_currency="INR")
    )
    svc.register_category(cat_sofa, "Sofas")
    svc.register_category(cat_table, "Tables")
    svc.register_category(cat_lamp, "Lighting")

    now = datetime.now(UTC)
    svc.register_offer(
        CatalogueOfferLookup(
            product_id=prod_id, variant_id=var_id, offer_id=off_id, category_id=cat_sofa,
            item_name="Teak Sofa", unit_price=Decimal("40000.00"), currency="INR",
            observed_at=now - timedelta(hours=30), is_eligible=True,  # stale (>24h)
        )
    )
    svc.register_offer(
        CatalogueOfferLookup(
            product_id=prod_id, variant_id=var_id, offer_id=off_usd_id, category_id=cat_sofa,
            item_name="Teak Sofa USD", unit_price=Decimal("500.00"), currency="USD",
            observed_at=now, is_eligible=True,
        )
    )
    return {
        "svc": svc, "owner": owner, "other": other, "proj": proj, "room": room,
        "cat_sofa": cat_sofa, "cat_table": cat_table, "cat_lamp": cat_lamp,
        "prod_id": prod_id, "var_id": var_id, "off_id": off_id, "off_usd_id": off_usd_id,
        "rev1": rev1, "rev2": rev2,
    }


class TestRoomBudgetPlanner(unittest.TestCase):
    def test_strict_decimal_validation_and_allocation_rules(self) -> None:
        fx = _fixture()
        svc, owner, proj, room = fx["svc"], fx["owner"], fx["proj"], fx["room"]

        # Float and bool monetary values rejected.
        with self.assertRaises(ValidationError):
            CreateBudgetPlanRequest(name="Living", total_budget=100.5)  # type: ignore[arg-type]
        with self.assertRaises(ValidationError):
            CreateBudgetPlanRequest(name="Living", total_budget=True)  # type: ignore[arg-type]
        with self.assertRaises(ValidationError):
            CreateBudgetPlanRequest(name="Living", total_budget=Decimal("-1.00"))
        with self.assertRaises(ValidationError):
            CreateBudgetPlanRequest(name="Living", total_budget=Decimal("10.123"))

        plan = svc.create_plan(
            user_id=owner, project_id=proj, room_id=room,
            payload=CreateBudgetPlanRequest(
                name="Living Room Plan",
                total_budget=Decimal("100000.00"),
                contingency_amount=Decimal("10000.00"),
                design_revision_id=fx["rev1"],
            ),
        )
        self.assertEqual(plan.currency, "INR")

        # Contingency + allocations > total rejected.
        with self.assertRaises(AppError) as cap_exc:
            svc.replace_allocations(
                user_id=owner, budget_id=plan.id, expected_version=plan.version,
                allocations=[
                    BudgetAllocationInput(category_id=fx["cat_sofa"], allocated_amount=Decimal("70000.00")),
                    BudgetAllocationInput(category_id=fx["cat_table"], allocated_amount=Decimal("25000.00")),
                ],
            )
        self.assertEqual(cap_exc.exception.code, "ALLOCATION_EXCEEDS_BUDGET")

        allocs = svc.replace_allocations(
            user_id=owner, budget_id=plan.id, expected_version=plan.version,
            allocations=[
                BudgetAllocationInput(category_id=fx["cat_sofa"], allocated_amount=Decimal("50000.00")),
                BudgetAllocationInput(category_id=fx["cat_table"], allocated_amount=Decimal("25000.00")),
            ],
        )
        self.assertEqual(len(allocs), 2)

        # Deterministic allocation suggestions use Decimal and emit disclaimer, zero AI.
        sug = BudgetAllocationService.suggest_allocations(
            room_type="living_room", currency="INR",
            total_budget=Decimal("100000.00"), contingency_amount=Decimal("10000.00"),
            categories=[(fx["cat_sofa"], "sofas", "Sofas"), (fx["cat_table"], "tables", "Tables")],
        )
        self.assertFalse(sug.paid_ai_triggered)
        self.assertEqual(sum((x.suggested_amount for x in sug.items), Decimal("0.00")), Decimal("90000.00"))

    def test_calculations_mixed_currency_stale_refresh_revisions_and_zero_budget(self) -> None:
        fx = _fixture()
        svc, owner, proj, room = fx["svc"], fx["owner"], fx["proj"], fx["room"]
        plan = svc.create_plan(
            user_id=owner, project_id=proj, room_id=room,
            payload=CreateBudgetPlanRequest(
                name="Main Plan", total_budget=Decimal("100000.00"),
                contingency_amount=Decimal("5000.00"), design_revision_id=fx["rev1"],
            ),
        )
        svc.replace_allocations(
            user_id=owner, budget_id=plan.id, expected_version=plan.version,
            allocations=[BudgetAllocationInput(category_id=fx["cat_sofa"], allocated_amount=Decimal("45000.00"))],
        )
        plan = svc.get_plan(user_id=owner, budget_id=plan.id)

        # Mixed currency offer rejected cleanly.
        with self.assertRaises(AppError) as cur_exc:
            svc.add_item(
                user_id=owner, budget_id=plan.id,
                payload=CreateBudgetItemRequest(
                    expected_version=plan.version, category_id=fx["cat_sofa"], item_name="USD Sofa",
                    product_id=fx["prod_id"], variant_id=fx["var_id"], retailer_offer_id=fx["off_usd_id"],
                ),
            )
        self.assertEqual(cur_exc.exception.code, "CURRENCY_MISMATCH")

        # Catalogue offer ignores client-submitted price and resolves server-side price (40000.00).
        item_cat = svc.add_item(
            user_id=owner, budget_id=plan.id,
            payload=CreateBudgetItemRequest(
                expected_version=plan.version, category_id=fx["cat_sofa"], item_name="Teak Sofa",
                quantity=1, product_id=fx["prod_id"], variant_id=fx["var_id"], retailer_offer_id=fx["off_id"],
                estimated_unit_price=Decimal("1.00"),
            ),
        )
        self.assertEqual(item_cat.estimated_unit_price, Decimal("40000.00"))
        self.assertEqual(item_cat.price_source, "catalogue_offer")
        self.assertEqual(item_cat.price_freshness, "stale")

        # Duplicate offer rejected unless allow_duplicate_catalogue_item=True.
        plan = svc.get_plan(user_id=owner, budget_id=plan.id)
        with self.assertRaises(AppError) as dup_exc:
            svc.add_item(
                user_id=owner, budget_id=plan.id,
                payload=CreateBudgetItemRequest(
                    expected_version=plan.version, category_id=fx["cat_sofa"], item_name="Teak Sofa",
                    product_id=fx["prod_id"], variant_id=fx["var_id"], retailer_offer_id=fx["off_id"],
                ),
            )
        self.assertEqual(dup_exc.exception.code, "DUPLICATE_CATALOGUE_ITEM")

        # Add unpriced manual planned item -> summary MUST be incomplete_pricing!
        item_unpriced = svc.add_item(
            user_id=owner, budget_id=plan.id,
            payload=CreateBudgetItemRequest(
                expected_version=plan.version, category_id=fx["cat_lamp"], item_name="Mystery Lamp",
            ),
        )
        sum_inc = svc.get_summary(user_id=owner, budget_id=plan.id)
        self.assertFalse(sum_inc.is_projection_complete)
        self.assertEqual(sum_inc.status_indicator, "incomplete_pricing")
        self.assertEqual(sum_inc.unpriced_item_count, 1)
        self.assertEqual(sum_inc.stale_price_count, 1)

        # Mark excluded -> drops from active totals; projection complete again!
        plan = svc.get_plan(user_id=owner, budget_id=plan.id)
        svc.update_item(
            user_id=owner, budget_id=plan.id, item_id=item_unpriced.id,
            payload=UpdateBudgetItemRequest(expected_version=plan.version, expense_status="excluded"),
        )
        # Mark sofa purchased at 38000 (below 40000 estimate -> savings 2000, counted ONCE).
        plan = svc.get_plan(user_id=owner, budget_id=plan.id)
        svc.update_item(
            user_id=owner, budget_id=plan.id, item_id=item_cat.id,
            payload=UpdateBudgetItemRequest(
                expected_version=plan.version, expense_status="purchased", actual_unit_price=Decimal("38000.00")
            ),
        )
        sum_ok = svc.get_summary(user_id=owner, budget_id=plan.id)
        self.assertTrue(sum_ok.is_projection_complete)
        self.assertEqual(sum_ok.confirmed_purchase_subtotal, Decimal("38000.00"))
        self.assertEqual(sum_ok.remaining_planned_expenditure, Decimal("0.00"))
        self.assertEqual(sum_ok.projected_total_expenditure, Decimal("38000.00"))
        self.assertEqual(sum_ok.potential_savings, Decimal("2000.00"))
        self.assertEqual(sum_ok.excluded_item_count, 1)
        self.assertEqual(sum_ok.status_indicator, "within_budget")
        self.assertFalse(sum_ok.paid_ai_triggered)

        # Preview price refresh (non-mutating), then explicit apply with OCC.
        svc.register_offer(
            CatalogueOfferLookup(
                product_id=fx["prod_id"], variant_id=fx["var_id"], offer_id=fx["off_id"], category_id=fx["cat_sofa"],
                item_name="Teak Sofa", unit_price=Decimal("42500.00"), currency="INR",
                observed_at=datetime.now(UTC), is_eligible=True,
            )
        )
        preview = svc.refresh_prices(
            user_id=owner, budget_id=plan.id, apply=False, expected_version=None, item_ids=[]
        )
        self.assertFalse(preview.applied)
        self.assertTrue(preview.proposals[0].price_changed)
        self.assertEqual(svc.list_items(user_id=owner, budget_id=plan.id).items[0].estimated_unit_price, Decimal("40000.00"))

        plan = svc.get_plan(user_id=owner, budget_id=plan.id)
        applied = svc.refresh_prices(
            user_id=owner, budget_id=plan.id, apply=True, expected_version=plan.version, item_ids=[item_cat.id]
        )
        self.assertTrue(applied.applied)
        refreshed_item = svc.list_items(user_id=owner, budget_id=plan.id).items[0]
        self.assertEqual(refreshed_item.estimated_unit_price, Decimal("42500.00"))
        self.assertEqual(refreshed_item.actual_unit_price, Decimal("38000.00"))  # actual untouched!

        # Revision change marks existing item outdated WITHOUT deleting it.
        plan = svc.get_plan(user_id=owner, budget_id=plan.id)
        svc.update_plan(
            user_id=owner, budget_id=plan.id,
            payload=UpdateBudgetPlanRequest(expected_version=plan.version, design_revision_id=fx["rev2"]),
        )
        self.assertTrue(svc.list_items(user_id=owner, budget_id=plan.id).items[0].outdated_design_association)

        # Cross-user access blocked & archive makes read-only.
        with self.assertRaises(AppError):
            svc.get_plan(user_id=fx["other"], budget_id=plan.id)
        plan = svc.get_plan(user_id=owner, budget_id=plan.id)
        svc.archive_plan(user_id=owner, budget_id=plan.id, expected_version=plan.version)
        plan = svc.get_plan(user_id=owner, budget_id=plan.id)
        with self.assertRaises(AppError) as arch_exc:
            svc.update_plan(
                user_id=owner, budget_id=plan.id,
                payload=UpdateBudgetPlanRequest(expected_version=plan.version, name="Rename"),
            )
        self.assertEqual(arch_exc.exception.code, "BUDGET_PLAN_ARCHIVED")

        # Zero-budget plan handles utilization cleanly.
        zero_plan = svc.create_plan(
            user_id=owner, project_id=proj, room_id=room,
            payload=CreateBudgetPlanRequest(name="Zero", total_budget=Decimal("0.00")),
        )
        z_sum = svc.get_summary(user_id=owner, budget_id=zero_plan.id)
        self.assertIsNone(z_sum.budget_utilization_percentage)
        self.assertEqual(z_sum.status_indicator, "zero_budget")

    def test_budget_api_endpoints_auth_503_and_crud(self) -> None:
        fx = _fixture()
        svc = fx["svc"]

        class _Backend:
            async def create_plan(self, *, user_id, project_id, room_id, payload):
                return svc.create_plan(user_id=user_id, project_id=project_id, room_id=room_id, payload=payload)

            async def list_room_plans(self, *, user_id, project_id, room_id):
                return svc.list_room_plans(user_id=user_id, project_id=project_id, room_id=room_id)

            async def get_plan(self, *, user_id, budget_id):
                return svc.get_plan(user_id=user_id, budget_id=budget_id)

            async def update_plan(self, *, user_id, budget_id, payload):
                return svc.update_plan(user_id=user_id, budget_id=budget_id, payload=payload)

            async def archive_plan(self, *, user_id, budget_id, expected_version):
                return svc.archive_plan(user_id=user_id, budget_id=budget_id, expected_version=expected_version)

            async def get_summary(self, *, user_id, budget_id):
                return svc.get_summary(user_id=user_id, budget_id=budget_id)

            async def get_allocations(self, *, user_id, budget_id):
                return svc.get_allocations(user_id=user_id, budget_id=budget_id)

            async def replace_allocations(self, *, user_id, budget_id, payload):
                return svc.replace_allocations(
                    user_id=user_id, budget_id=budget_id,
                    expected_version=payload.expected_version, allocations=payload.allocations,
                )

            async def list_items(self, *, user_id, budget_id, offset, limit):
                return svc.list_items(user_id=user_id, budget_id=budget_id, offset=offset, limit=limit)

            async def add_item(self, *, user_id, budget_id, payload):
                return svc.add_item(user_id=user_id, budget_id=budget_id, payload=payload)

            async def update_item(self, *, user_id, budget_id, item_id, payload):
                return svc.update_item(user_id=user_id, budget_id=budget_id, item_id=item_id, payload=payload)

            async def delete_item(self, *, user_id, budget_id, item_id, expected_version):
                svc.delete_item(user_id=user_id, budget_id=budget_id, item_id=item_id, expected_version=expected_version)

            async def refresh_prices(self, *, user_id, budget_id, payload):
                return svc.refresh_prices(
                    user_id=user_id, budget_id=budget_id, apply=payload.apply,
                    expected_version=payload.expected_version, item_ids=payload.item_ids,
                )

        def _app(*, injected: bool, uid: UUID | None) -> FastAPI:
            app = FastAPI()
            s = get_settings().model_copy(update={"app_env": "testing"})
            app.state.settings = s
            register_exception_handlers(app, s)
            app.include_router(api_v1_router, prefix="/api/v1")
            if injected:
                app.state.room_budget_backend = _Backend()
            if uid is not None:
                async def _u() -> AuthenticatedUser:
                    return AuthenticatedUser(
                        user_id=uid, email="u@example.test", role="authenticated",
                        aal="aal1", issuer="https://example.supabase.co/auth/v1", session_id=str(uuid4()),
                    )
                app.dependency_overrides[get_current_user] = _u
            return app

        base_url = f"/api/v1/projects/{fx['proj']}/rooms/{fx['room']}/budget-plans"
        with TestClient(_app(injected=False, uid=fx["owner"])) as c:
            self.assertEqual(c.get(base_url).status_code, 503)
        with TestClient(_app(injected=True, uid=None)) as c:
            self.assertEqual(c.get(base_url).status_code, 401)
        with TestClient(_app(injected=True, uid=fx["owner"])) as c:
            r201 = c.post(base_url, json={"name": "API Plan", "total_budget": "50000.00", "contingency_amount": "5000.00"})
            self.assertEqual(r201.status_code, 201)
            self.assertEqual(r201.headers.get("cache-control"), "private, no-store")
            bid = r201.json()["id"]
            r_sum = c.get(f"/api/v1/budget-plans/{bid}/summary")
            self.assertEqual(r_sum.status_code, 200)
            self.assertEqual(r_sum.json()["total_budget"], "50000.00")
            self.assertFalse(r_sum.json()["paid_ai_triggered"])


if __name__ == "__main__":
    unittest.main()
