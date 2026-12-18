"""Comprehensive unit, concurrency, API & SQL hygiene tests for PART 12.13 cost controls."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
import unittest
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
import httpx

from app.core.config import get_settings
from app.core.errors import (
    AIBudgetExceededError,
    AICreditsInsufficientError,
    AIDisabledError,
    AIPricingUnavailableError,
    AIRateLimitedHttpError,
)
from app.core.security import SupabaseJwtVerifier
from app.main import create_application
from app.schemas.ai_cost_controls import CreditAccountSummary, ProviderPricingRecord
from app.services.ai_cost_controls import (
    AICostMonitoringService,
    AIPricingService,
    AIRateLimitService,
    CreditLedgerService,
    QuotaService,
    SpendingAuthorizationService,
    SpendingReservationService,
    UsageReconciliationService,
    build_default_dev_quota_policy,
    current_utc_windows,
    quantize_money,
)
from tests.jwt_fixtures import (
    TEST_PUBLISHABLE_KEY,
    TEST_SUPABASE_URL,
    USER_A_ID,
    USER_B_ID,
    EphemeralEcKeypair,
)
from tests.storage_fixtures import TEST_SECRET_KEY
from tests.workflow_fixtures import MockWorkflowSupabaseBackend

_REPO_ROOT = Path(__file__).resolve().parents[2]


class AICostControlsEngineTests(unittest.TestCase):
    """Covers Decimal precision, pricing, quotas, credits, reservations, reconciliation, alerts & SQL."""

    def setUp(self) -> None:
        self.settings = get_settings(
            env_file=None,
            app_env="testing",
            ai_enabled=True,
            ai_vision_enabled=True,
            ai_image_generation_enabled=True,
            ai_generation_emergency_disable=False,
            ai_test_adapters_enabled=True,
            ai_vision_provider="deterministic_test",
            ai_vision_model="ruumivo-test-vision-v1",
            ai_image_provider="deterministic_test",
            ai_image_model="ruumivo-test-image-v1",
        )
        self.now = datetime(2026, 12, 19, 10, 0, tzinfo=UTC)
        self.verified_img_pricing = ProviderPricingRecord(
            id=uuid4(),
            provider="deterministic_test",
            model="ruumivo-test-image-v1",
            operation_type="image_generation",
            pricing_version="test-v1",
            billing_currency="USD",
            pricing_unit="per_image",
            pricing_rules={"conservative_per_image": "0.067200"},
            effective_from=self.now - timedelta(days=1),
            verified_at=self.now - timedelta(days=1),
            is_active=True,
        )
        self.verified_vis_pricing = ProviderPricingRecord(
            id=uuid4(),
            provider="deterministic_test",
            model="ruumivo-test-vision-v1",
            operation_type="room_analysis",
            pricing_version="test-v1",
            billing_currency="USD",
            pricing_unit="per_million_tokens",
            pricing_rules={"input_per_million": "0.30", "output_per_million": "2.50"},
            effective_from=self.now - timedelta(days=1),
            verified_at=self.now - timedelta(days=1),
            is_active=True,
        )

    def test_decimal_precision_and_pricing_guards(self) -> None:
        self.assertEqual(quantize_money(Decimal("0.0450004")), Decimal("0.045000"))
        self.assertEqual(quantize_money(Decimal("0.0450005")), Decimal("0.045001"))
        with self.assertRaises(TypeError):
            quantize_money(0.045)  # type: ignore[arg-type]

        # Unverified pricing record is strictly rejected even if is_active=True
        unverified = self.verified_img_pricing.model_copy(update={"verified_at": None})
        with self.assertRaises(AIPricingUnavailableError):
            AIPricingService([unverified]).require_active_pricing(
                provider="deterministic_test",
                model="ruumivo-test-image-v1",
                operation_type="image_generation",
                at=self.now,
            )

        # Missing / expired pricing blocked cleanly
        expired = self.verified_img_pricing.model_copy(
            update={"effective_until": self.now - timedelta(minutes=1)}
        )
        with self.assertRaises(AIPricingUnavailableError):
            AIPricingService([expired]).require_active_pricing(
                provider="deterministic_test",
                model="ruumivo-test-image-v1",
                operation_type="image_generation",
                at=self.now,
            )

        svc = AIPricingService([self.verified_img_pricing, self.verified_vis_pricing])
        self.assertEqual(
            svc.calculate_max_operation_cost(self.verified_img_pricing, image_count=3),
            Decimal("0.201600"),
        )
        self.assertEqual(
            svc.calculate_max_operation_cost(
                self.verified_vis_pricing,
                image_count=0,
                max_input_tokens=3000,
                max_output_tokens=1200,
            ),
            Decimal("0.003900"),
        )

    def test_quota_windows_and_estimate_reuse_savings(self) -> None:
        day_start, next_day, month_start, next_month = current_utc_windows(self.now)
        self.assertEqual(day_start, datetime(2026, 12, 19, 0, 0, tzinfo=UTC))
        self.assertEqual(next_day, datetime(2026, 12, 20, 0, 0, tzinfo=UTC))
        self.assertEqual(month_start, datetime(2026, 12, 1, 0, 0, tzinfo=UTC))
        self.assertEqual(next_month, datetime(2027, 1, 1, 0, 0, tzinfo=UTC))

        policy = build_default_dev_quota_policy(self.settings)
        blocked = QuotaService().evaluate_quota(
            policy=policy,
            daily_requests_used=3,
            daily_designs_used=6,
            monthly_designs_used=12,
            pending_groups=0,
            concurrent_groups=0,
            requested_count=2,
            now=self.now,
        )
        self.assertFalse(blocked.generation_eligible)
        self.assertGreaterEqual(len(blocked.restriction_reasons), 2)

        auth = SpendingAuthorizationService(
            settings=self.settings,
            pricing_service=AIPricingService([self.verified_img_pricing, self.verified_vis_pricing]),
        )
        est_fresh = auth.build_generation_estimate(
            policy=policy,
            variation_mode="same_style",
            variation_count=2,
            has_compatible_analysis=False,
            daily_requests_used=0,
            daily_designs_used=0,
            monthly_designs_used=0,
            pending_groups=0,
            concurrent_groups=0,
            now=self.now,
        )
        est_reused = auth.build_generation_estimate(
            policy=policy,
            variation_mode="same_style",
            variation_count=2,
            has_compatible_analysis=True,
            daily_requests_used=0,
            daily_designs_used=0,
            monthly_designs_used=0,
            pending_groups=0,
            concurrent_groups=0,
            now=self.now,
        )
        assert est_fresh.conservative_max_reservation is not None
        assert est_reused.conservative_max_reservation is not None
        self.assertGreater(est_fresh.conservative_max_reservation, est_reused.conservative_max_reservation)
        self.assertEqual(est_reused.conservative_max_reservation, Decimal("0.134400"))

    def test_credit_ledger_idempotency_and_concurrent_reservation_safety(self) -> None:
        ledger = CreditLedgerService()
        uid = UUID(USER_A_ID)
        _, created_1 = ledger.apply_event(
            event_key="grant:init-3",
            user_id=uid,
            entry_type="grant",
            amount=3,
            reason="Test development credit grant",
        )
        _, created_2 = ledger.apply_event(
            event_key="grant:init-3",
            user_id=uid,
            entry_type="grant",
            amount=3,
            reason="Duplicate replay grant",
        )
        self.assertTrue(created_1)
        self.assertFalse(created_2)
        self.assertEqual(ledger.get_summary(uid).available_credits, 3)

        # 10 concurrent threads race for 3 credits -> EXACTLY 3 succeed, 7 fail!
        def _attempt(idx: int) -> bool:
            try:
                ledger.apply_event(
                    event_key=f"reserve:race:{idx}",
                    user_id=uid,
                    entry_type="reserve",
                    amount=1,
                    reason="Concurrent reservation test",
                )
                return True
            except AICreditsInsufficientError:
                return False

        with ThreadPoolExecutor(max_workers=10) as pool:
            results = list(pool.map(_attempt, range(10)))
        self.assertEqual(results.count(True), 3)
        self.assertEqual(results.count(False), 7)
        snap = ledger.get_summary(uid)
        self.assertEqual(snap.available_credits, 0)
        self.assertEqual(snap.reserved_credits, 3)

        ledger.apply_event(event_key="consume:0", user_id=uid, entry_type="consume", amount=2, reason="Confirmed usage")
        ledger.apply_event(event_key="release:0", user_id=uid, entry_type="release", amount=1, reason="Pre-dispatch cancel")
        final = ledger.get_summary(uid)
        self.assertEqual(final.available_credits, 1)
        self.assertEqual(final.reserved_credits, 0)

    def test_reservations_no_double_counting_reconciliation_overage_and_uncertain(self) -> None:
        mgr = SpendingReservationService()
        rec_svc = UsageReconciliationService(mgr)
        uid = UUID(USER_A_ID)
        gid = uuid4()

        # Parent + 2 children: total_outstanding sums children ONLY (no double counting!)
        parent, _ = mgr.reserve(
            user_id=uid,
            generation_request_id=gid,
            operation_id=None,
            parent_reservation_id=None,
            pricing_version_id=self.verified_img_pricing.id,
            policy_version_id=None,
            currency="USD",
            reserved_amount=Decimal("0.140000"),
        )
        child_1, _ = mgr.reserve(
            user_id=uid,
            generation_request_id=gid,
            operation_id=uuid4(),
            parent_reservation_id=parent.id,
            pricing_version_id=self.verified_img_pricing.id,
            policy_version_id=None,
            currency="USD",
            reserved_amount=Decimal("0.070000"),
        )
        child_2, dup = mgr.reserve(
            user_id=uid,
            generation_request_id=gid,
            operation_id=child_1.operation_id,
            parent_reservation_id=parent.id,
            pricing_version_id=self.verified_img_pricing.id,
            policy_version_id=None,
            currency="USD",
            reserved_amount=Decimal("0.070000"),
        )
        self.assertFalse(dup)
        self.assertEqual(child_1.id, child_2.id)
        child_3, _ = mgr.reserve(
            user_id=uid,
            generation_request_id=gid,
            operation_id=uuid4(),
            parent_reservation_id=parent.id,
            pricing_version_id=self.verified_img_pricing.id,
            policy_version_id=None,
            currency="USD",
            reserved_amount=Decimal("0.070000"),
        )
        self.assertEqual(mgr.total_outstanding(currency="USD"), Decimal("0.140000"))
        # Different currency strictly isolated
        self.assertEqual(mgr.total_outstanding(currency="INR"), Decimal("0.000000"))

        # Actual > reserved records overage cleanly without truncation; repeated call is idempotent
        settled, changed = rec_svc.reconcile_operation(
            reservation_id=child_1.id,
            outcome="succeeded",
            actual_cost=Decimal("0.095000"),
        )
        self.assertTrue(changed)
        self.assertEqual(settled.reconciled_amount, Decimal("0.095000"))
        self.assertEqual(settled.overage_amount, Decimal("0.025000"))
        _, changed_again = rec_svc.reconcile_operation(
            reservation_id=child_1.id,
            outcome="failed_pre_dispatch",
        )
        self.assertFalse(changed_again)

        # Uncertain outcome retains outstanding liability cleanly
        unc, _ = rec_svc.reconcile_operation(
            reservation_id=child_3.id,
            outcome="outcome_uncertain",
        )
        self.assertEqual(unc.reservation_status, "reconciliation_required")
        self.assertEqual(mgr.total_outstanding(currency="USD"), Decimal("0.070000"))

    def test_global_budget_emergency_gate_rate_limit_alerts_and_monitoring(self) -> None:
        auth = SpendingAuthorizationService(
            settings=self.settings,
            pricing_service=AIPricingService([self.verified_img_pricing]),
        )
        with self.assertRaises(AIBudgetExceededError):
            auth.check_global_budget_window(
                currency="USD",
                budget_limit=None,
                accounted_spend=Decimal("0"),
                outstanding_reservations=Decimal("0"),
                unresolved_spend=Decimal("0"),
                requested_reserve=Decimal("0.05"),
            )
        with self.assertRaises(AIBudgetExceededError):
            auth.check_global_budget_window(
                currency="USD",
                budget_limit=Decimal("1.00"),
                accounted_spend=Decimal("0.70"),
                outstanding_reservations=Decimal("0.20"),
                unresolved_spend=Decimal("0.08"),
                requested_reserve=Decimal("0.05"),
            )
        with self.assertRaises(AIDisabledError):
            auth.assert_runtime_gate_open(
                operation_type="image_generation",
                runtime_emergency_disable=True,
            )

        limiter = AIRateLimitService()
        limiter.check_and_record(scope_key="submit:u1", limit=2, window_seconds=60)
        limiter.check_and_record(scope_key="submit:u1", limit=2, window_seconds=60)
        with self.assertRaises(AIRateLimitedHttpError):
            limiter.check_and_record(scope_key="submit:u1", limit=2, window_seconds=60)

        monitor = AICostMonitoringService()
        first = monitor.evaluate_budget_alerts(
            window_scope="monthly:2026-12",
            budget_limit=Decimal("10.00"),
            total_committed=Decimal("9.20"),
        )
        self.assertEqual([a.threshold_pct for a in first], [50, 80, 90])
        second = monitor.evaluate_budget_alerts(
            window_scope="monthly:2026-12",
            budget_limit=Decimal("10.00"),
            total_committed=Decimal("9.50"),
        )
        self.assertEqual(second, [])

        snap = monitor.build_monitoring_snapshot(
            currency="USD",
            daily_spend=Decimal("0.50"),
            monthly_spend=Decimal("3.00"),
            outstanding_reservations=Decimal("0.20"),
            unresolved_spend=Decimal("0.10"),
            monthly_budget_limit=Decimal("10.00"),
            total_requests=10,
            requested_designs=12,
            available_designs=8,
            failed_ops=2,
            cancelled_ops=1,
            quota_rejections=3,
            spending_rejections=1,
            reconciliation_backlog=1,
            confirmed_billed_count=6,
            estimated_cost_count=2,
            emergency_ai_disabled=True,
        )
        self.assertEqual(snap.average_cost_per_available_design, Decimal("0.375000"))
        self.assertEqual(snap.available_authorized_budget, Decimal("6.700000"))
        self.assertEqual(len(snap.alerts), 3)

    def test_sql_migration_rls_and_append_only_hygiene(self) -> None:
        sql = (
            _REPO_ROOT / "supabase/migrations/20261219000300_ai_cost_controls_and_quotas.sql"
        ).read_text(encoding="utf-8")
        self.assertIn("ai_pricing_active_requires_verified", sql)
        self.assertIn("prevent_append_only_ledger_mutation", sql)
        self.assertIn("trg_ai_credit_ledger_append_only", sql)
        self.assertIn("trg_ai_admin_audit_append_only", sql)
        self.assertIn("SET search_path = ''", sql)
        self.assertNotIn("GRANT SELECT ON TABLE public.ai_provider_pricing", sql)
        self.assertNotIn("GRANT SELECT ON TABLE public.ai_global_budget_windows", sql)
        self.assertNotIn("GRANT SELECT ON TABLE public.ai_spending_reservations", sql)
        self.assertNotIn("GRANT SELECT ON TABLE public.ai_runtime_controls", sql)


class AICostControlsApiTests(unittest.TestCase):
    """Covers /ai/quotas/me, /ai/credits/me, /ai/usage/me, /estimate & fail-closed /admin/ai-usage."""

    def setUp(self) -> None:
        self.keypair = EphemeralEcKeypair("cost-api-kid")
        self.backend = MockWorkflowSupabaseBackend(self.keypair)
        self.settings = get_settings(
            env_file=None,
            app_env="testing",
            supabase_url=TEST_SUPABASE_URL,
            supabase_publishable_key=TEST_PUBLISHABLE_KEY,
            supabase_secret_key=TEST_SECRET_KEY,
            ai_enabled=False,
            ai_generation_emergency_disable=True,
        )
        self.app = create_application(self.settings)
        self.app.state.supabase_http_client = httpx.AsyncClient(
            transport=httpx.MockTransport(self.backend.handle_request)
        )
        self.app.state.jwt_verifier = SupabaseJwtVerifier(
            self.settings,
            http_client=self.app.state.supabase_http_client,
        )
        self.project_a = self.backend.seed_project(
            user_id=USER_A_ID, title="Quota Studio", status="active"
        )
        self.room_a = self.backend.seed_room(
            project_id=self.project_a["id"],
            name="Living Room",
            room_type="living_room",
        )
        self.token_a = self.keypair.issue_token(sub=USER_A_ID)
        self.token_b = self.keypair.issue_token(sub=USER_B_ID)
        self.client = TestClient(self.app)

    def tearDown(self) -> None:
        import asyncio
        asyncio.run(self.app.state.supabase_http_client.aclose())
        self.client.close()

    def test_user_usage_endpoints_and_fail_closed_admin_guard(self) -> None:
        # Unauthenticated rejected (401)
        self.assertEqual(self.client.get("/api/v1/ai/quotas/me").status_code, 401)
        self.assertEqual(self.client.get("/api/v1/admin/ai-usage").status_code, 401)

        headers_a = {"Authorization": f"Bearer {self.token_a}"}
        headers_b = {"Authorization": f"Bearer {self.token_b}"}

        q = self.client.get("/api/v1/ai/quotas/me", headers=headers_a)
        self.assertEqual(q.status_code, 200)
        self.assertEqual(q.headers.get("cache-control"), "private, no-store")
        q_json = q.json()
        self.assertEqual(q_json["daily_designs_limit"], 6)
        self.assertFalse(q_json["generation_eligible"])  # emergency_disable=True!
        self.assertNotIn("budget_limit", q.text)
        self.assertNotIn("pricing_rules", q.text)

        c = self.client.get("/api/v1/ai/credits/me", headers=headers_a)
        self.assertEqual(c.status_code, 200)
        self.assertEqual(c.json()["available_credits"], 0)

        u = self.client.get("/api/v1/ai/usage/me", headers=headers_a)
        self.assertEqual(u.status_code, 200)
        self.assertEqual(u.json()["total_operations_month"], 0)

        est_url = f"/api/v1/projects/{self.project_a['id']}/rooms/{self.room_a['id']}/generations/estimate"
        est_a = self.client.post(
            est_url,
            json={"variation_mode": "same_style", "variation_count": 2},
            headers=headers_a,
        )
        self.assertEqual(est_a.status_code, 200)
        self.assertEqual(est_a.json()["requested_count"], 2)

        # Cross-user estimate strictly rejected (404)
        est_b = self.client.post(
            est_url,
            json={"variation_mode": "single", "variation_count": 1},
            headers=headers_b,
        )
        self.assertEqual(est_b.status_code, 404)

        # Admin endpoint strictly fail-closed (403) even for valid authenticated user!
        adm = self.client.get("/api/v1/admin/ai-usage", headers=headers_a)
        self.assertEqual(adm.status_code, 403)
        self.assertEqual(adm.json()["error"]["code"], "ADMIN_AUTHORIZATION_NOT_CONFIGURED")
