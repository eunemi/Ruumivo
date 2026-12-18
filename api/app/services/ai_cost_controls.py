"""Centralized Decimal-safe AI Cost Controls, Pricing, Quota, Credit & Reconciliation Services."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
import threading
import time
from typing import Any, Literal
from uuid import UUID, uuid4

from app.core.config import Settings
from app.core.errors import (
    AIBudgetExceededError,
    AICreditsInsufficientError,
    AIDisabledError,
    AIPricingUnavailableError,
    AIQuotaExceededError,
    AIRateLimitedHttpError,
)
from app.core.logging import get_logger
from app.schemas.ai_cost_controls import (
    AdminCostMonitoringSnapshot,
    AlertSeverity,
    CreditAccountSummary,
    CreditEntryType,
    CreditLedgerEvent,
    GenerationEstimateResponse,
    ProviderPricingRecord,
    QuotaPolicySnapshot,
    ReservationStatus,
    SpendingAlertRecord,
    SpendingReservationRecord,
    UserQuotaSummaryResponse,
)
from app.schemas.generations import VariationMode

_logger = get_logger("ruumivo.api.services.ai_cost_controls")

MICRO_USD = Decimal("0.000001")
ALERT_THRESHOLDS: tuple[int, ...] = (50, 80, 90, 100)


def quantize_money(value: Decimal) -> Decimal:
    """Rounds monetary amounts cleanly using ROUND_HALF_UP to 6 decimal places (NUMERIC(14,6))."""
    if isinstance(value, float):
        raise TypeError("Binary float arithmetic is forbidden for monetary accounting; use Decimal.")
    return value.quantize(MICRO_USD, rounding=ROUND_HALF_UP)


def current_utc_windows(now: datetime | None = None) -> tuple[datetime, datetime, datetime, datetime]:
    """Returns (daily_start, next_daily_reset, monthly_start, next_monthly_reset) in UTC."""
    ref = (now or datetime.now(UTC)).astimezone(UTC)
    day_start = datetime(ref.year, ref.month, ref.day, tzinfo=UTC)
    next_day = day_start + timedelta(days=1)
    month_start = datetime(ref.year, ref.month, 1, tzinfo=UTC)
    if ref.month == 12:
        next_month = datetime(ref.year + 1, 1, 1, tzinfo=UTC)
    else:
        next_month = datetime(ref.year, ref.month + 1, 1, tzinfo=UTC)
    return day_start, next_day, month_start, next_month


def build_default_dev_quota_policy(settings: Settings) -> QuotaPolicySnapshot:
    """Builds non-commercial development quota policy strictly from typed Settings."""
    return QuotaPolicySnapshot(
        policy_key="dev_default",
        policy_version="v1",
        max_requests_per_day=settings.ai_quota_max_requests_per_day,
        max_designs_per_day=settings.ai_quota_max_designs_per_day,
        max_requests_per_month=settings.ai_quota_max_designs_per_month,
        max_designs_per_month=settings.ai_quota_max_designs_per_month,
        max_variations_per_request=settings.ai_generation_max_variations,
        max_concurrent_groups=settings.ai_generation_max_concurrent_per_user,
        max_pending_groups=settings.ai_quota_max_pending_groups,
        max_billable_ops_per_request=settings.ai_generation_max_variations + 2,
        credits_per_design=settings.ai_credits_per_design,
        max_user_spend_usd=None,
    )


class AIPricingService:
    """Resolves verified, effective provider pricing rules using strict Decimal arithmetic."""

    def __init__(self, records: list[ProviderPricingRecord] | None = None) -> None:
        self._records: list[ProviderPricingRecord] = list(records or [])

    def require_active_pricing(
        self,
        *,
        provider: str,
        model: str,
        operation_type: Literal[
            "room_analysis",
            "image_generation",
            "image_editing",
            "geometry_evaluation",
        ],
        at: datetime | None = None,
    ) -> ProviderPricingRecord:
        now = (at or datetime.now(UTC)).astimezone(UTC)
        p_norm = provider.strip().lower()
        m_norm = model.strip().lower()
        for rec in self._records:
            if (
                rec.is_active
                and rec.verified_at is not None
                and rec.provider.lower() == p_norm
                and rec.model.lower() == m_norm
                and rec.operation_type == operation_type
                and rec.effective_from <= now
                and (rec.effective_until is None or now < rec.effective_until)
            ):
                return rec
        raise AIPricingUnavailableError(
            message=(
                f"No verified active pricing rule found for {p_norm}/{m_norm} ({operation_type}). "
                "Billable execution is blocked until approved pricing is configured."
            )
        )

    def calculate_max_operation_cost(
        self,
        pricing: ProviderPricingRecord,
        *,
        image_count: int = 1,
        max_input_tokens: int = 0,
        max_output_tokens: int = 0,
    ) -> Decimal:
        """Computes conservative upper-bound cost in billing_currency strictly with Decimal."""
        rules = pricing.pricing_rules
        if pricing.pricing_unit == "per_image":
            raw = rules.get("conservative_per_image") or rules.get("per_image")
            if raw is None:
                raise AIPricingUnavailableError(message="Image pricing tariff lacks per-image rate.")
            return quantize_money(Decimal(str(raw)) * Decimal(max(1, image_count)))
        if pricing.pricing_unit == "per_request":
            raw = rules.get("per_request")
            if raw is None:
                raise AIPricingUnavailableError(message="Request pricing tariff lacks per-request rate.")
            return quantize_money(Decimal(str(raw)))
        if pricing.pricing_unit in {"per_million_tokens", "hybrid"}:
            in_rate = Decimal(str(rules.get("input_per_million", "0")))
            out_rate = Decimal(str(rules.get("output_per_million", "0")))
            token_cost = (
                (Decimal(max(0, max_input_tokens)) * in_rate)
                + (Decimal(max(0, max_output_tokens)) * out_rate)
            ) / Decimal("1000000")
            img_base = Decimal(str(rules.get("conservative_per_image", "0"))) * Decimal(max(0, image_count))
            return quantize_money(token_cost + img_base)
        raise AIPricingUnavailableError(message=f"Unsupported pricing unit '{pricing.pricing_unit}'.")


class QuotaService:
    """Enforces UTC day/month request & design quotas and builds safe user quota summaries."""

    def evaluate_quota(
        self,
        *,
        policy: QuotaPolicySnapshot,
        daily_requests_used: int,
        daily_designs_used: int,
        monthly_designs_used: int,
        pending_groups: int,
        concurrent_groups: int,
        requested_count: int,
        credits: CreditAccountSummary | None = None,
        emergency_disabled: bool = False,
        now: datetime | None = None,
    ) -> UserQuotaSummaryResponse:
        _, next_day, _, next_month = current_utc_windows(now)
        reasons: list[str] = []

        if emergency_disabled:
            reasons.append("AI generation is currently paused by safety controls.")
        if requested_count > policy.max_variations_per_request:
            reasons.append(
                f"Requested {requested_count} concepts exceeds the maximum of {policy.max_variations_per_request}."
            )
        if daily_requests_used + 1 > policy.max_requests_per_day:
            reasons.append("Daily generation request limit reached.")
        if daily_designs_used + requested_count > policy.max_designs_per_day:
            reasons.append("Daily design allowance reached.")
        if monthly_designs_used + requested_count > policy.max_designs_per_month:
            reasons.append("Monthly design allowance reached.")
        if pending_groups >= policy.max_pending_groups:
            reasons.append("Maximum pending generation requests reached.")
        if concurrent_groups >= policy.max_concurrent_groups:
            reasons.append("Maximum active concurrent generations reached.")

        credits_enabled = bool(credits and credits.credits_enabled)
        avail_credits = credits.available_credits if credits else 0
        res_credits = credits.reserved_credits if credits else 0
        needed_credits = policy.credits_per_design * requested_count if credits_enabled else 0
        if credits_enabled and needed_credits > avail_credits:
            reasons.append("Insufficient generation credits available.")

        return UserQuotaSummaryResponse(
            policy_key=policy.policy_key,
            policy_version=policy.policy_version,
            daily_requests_used=daily_requests_used,
            daily_requests_limit=policy.max_requests_per_day,
            daily_designs_used=daily_designs_used,
            daily_designs_limit=policy.max_designs_per_day,
            daily_designs_remaining=max(0, policy.max_designs_per_day - daily_designs_used),
            monthly_designs_used=monthly_designs_used,
            monthly_designs_limit=policy.max_designs_per_month,
            monthly_designs_remaining=max(0, policy.max_designs_per_month - monthly_designs_used),
            pending_groups=pending_groups,
            max_pending_groups=policy.max_pending_groups,
            concurrent_groups=concurrent_groups,
            max_concurrent_groups=policy.max_concurrent_groups,
            max_variations_per_request=policy.max_variations_per_request,
            credits_enabled=credits_enabled,
            available_credits=avail_credits,
            reserved_credits=res_credits,
            generation_eligible=len(reasons) == 0,
            restriction_reasons=reasons,
            next_daily_reset_utc=next_day,
            next_monthly_reset_utc=next_month,
        )


class CreditLedgerService:
    """In-memory deterministic mirror of the append-only PostgreSQL credit ledger RPC."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._balances: dict[UUID, list[int]] = {}  # [available, reserved, lifetime_granted]
        self._events_by_key: dict[str, CreditLedgerEvent] = {}

    def get_summary(self, user_id: UUID, *, credits_enabled: bool = True) -> CreditAccountSummary:
        with self._lock:
            avail, res, life = self._balances.get(user_id, [0, 0, 0])
            return CreditAccountSummary(
                credits_enabled=credits_enabled,
                available_credits=avail,
                reserved_credits=res,
                lifetime_granted=life,
            )

    def apply_event(
        self,
        *,
        event_key: str,
        user_id: UUID,
        entry_type: CreditEntryType,
        amount: int,
        reason: str,
        generation_request_id: UUID | None = None,
        operation_id: UUID | None = None,
        actor_id: UUID | None = None,
    ) -> tuple[CreditLedgerEvent, bool]:
        if amount <= 0:
            raise ValueError("Credit ledger event amount must be strictly positive.")
        with self._lock:
            existing = self._events_by_key.get(event_key)
            if existing is not None:
                return existing, False

            avail, res, life = self._balances.get(user_id, [0, 0, 0])
            if entry_type == "grant":
                avail += amount
                life += amount
            elif entry_type == "reserve":
                if avail < amount:
                    raise AICreditsInsufficientError()
                avail -= amount
                res += amount
            elif entry_type == "consume":
                if res < amount:
                    raise ValueError("Cannot consume more credits than reserved.")
                res -= amount
            elif entry_type == "release":
                if res < amount:
                    raise ValueError("Cannot release more credits than reserved.")
                res -= amount
                avail += amount
            elif entry_type == "expire":
                if avail < amount:
                    raise AICreditsInsufficientError()
                avail -= amount
            elif entry_type == "authorized_adjustment":
                avail += amount

            self._balances[user_id] = [avail, res, life]
            evt = CreditLedgerEvent(
                event_key=event_key,
                user_id=user_id,
                entry_type=entry_type,
                amount=amount,
                balance_after_available=avail,
                balance_after_reserved=res,
                generation_request_id=generation_request_id,
                operation_id=operation_id,
                reason=reason,
                actor_id=actor_id,
                created_at=datetime.now(UTC),
            )
            self._events_by_key[event_key] = evt
            return evt, True


@dataclass(frozen=True)
class BudgetAuthorizationDecision:
    authorized: bool
    currency: str
    reserved_amount: Decimal
    available_before: Decimal
    available_after: Decimal


class SpendingAuthorizationService:
    """Centralized fail-closed billable execution gate enforcing global budgets & quotas."""

    def __init__(self, *, settings: Settings, pricing_service: AIPricingService) -> None:
        self._settings = settings
        self._pricing = pricing_service

    def assert_runtime_gate_open(
        self,
        *,
        operation_type: Literal["room_analysis", "image_generation"],
        runtime_emergency_disable: bool = False,
    ) -> None:
        if (
            self._settings.ai_generation_emergency_disable
            or runtime_emergency_disable
            or not self._settings.ai_enabled
        ):
            raise AIDisabledError(message="AI execution is halted by emergency safety controls.")
        if operation_type == "room_analysis" and not (
            self._settings.ai_vision_enabled or self._settings.ai_workflow_enabled
        ):
            raise AIDisabledError(message="AI vision analysis is currently disabled.")
        if operation_type == "image_generation" and not (
            self._settings.ai_image_generation_enabled or self._settings.ai_generation_enabled
        ):
            raise AIDisabledError(message="AI image generation is currently disabled.")

    def check_global_budget_window(
        self,
        *,
        currency: str,
        budget_limit: Decimal | None,
        accounted_spend: Decimal,
        outstanding_reservations: Decimal,
        unresolved_spend: Decimal,
        requested_reserve: Decimal,
    ) -> BudgetAuthorizationDecision:
        if budget_limit is None:
            raise AIBudgetExceededError(
                message="Global spending budget is not configured; unlimited spending is prohibited."
            )
        limit_q = quantize_money(budget_limit)
        used = quantize_money(accounted_spend) + quantize_money(outstanding_reservations) + quantize_money(unresolved_spend)
        req_q = quantize_money(requested_reserve)
        available_before = max(Decimal("0.000000"), limit_q - used)
        if used + req_q > limit_q:
            raise AIBudgetExceededError(
                message="Configured authorized AI spending budget is insufficient."
            )
        return BudgetAuthorizationDecision(
            authorized=True,
            currency=currency.upper(),
            reserved_amount=req_q,
            available_before=available_before,
            available_after=quantize_money(limit_q - used - req_q),
        )

    def build_generation_estimate(
        self,
        *,
        policy: QuotaPolicySnapshot,
        variation_mode: VariationMode,
        variation_count: int,
        has_compatible_analysis: bool,
        daily_requests_used: int,
        daily_designs_used: int,
        monthly_designs_used: int,
        pending_groups: int,
        concurrent_groups: int,
        credits: CreditAccountSummary | None = None,
        require_verified_pricing: bool = False,
        now: datetime | None = None,
    ) -> GenerationEstimateResponse:
        _, next_day, _, next_month = current_utc_windows(now)
        quota_eval = QuotaService().evaluate_quota(
            policy=policy,
            daily_requests_used=daily_requests_used,
            daily_designs_used=daily_designs_used,
            monthly_designs_used=monthly_designs_used,
            pending_groups=pending_groups,
            concurrent_groups=concurrent_groups,
            requested_count=variation_count,
            credits=credits,
            emergency_disabled=self._settings.ai_generation_emergency_disable,
            now=now,
        )
        reasons = list(quota_eval.restriction_reasons)
        pricing_version: str | None = None
        expected_cost: Decimal | None = None
        max_reserve: Decimal | None = None
        currency = "USD"

        if self._settings.ai_image_provider and self._settings.ai_image_model:
            try:
                img_pricing = self._pricing.require_active_pricing(
                    provider=self._settings.ai_image_provider,
                    model=self._settings.ai_image_model,
                    operation_type="image_generation",
                    at=now,
                )
                currency = img_pricing.billing_currency
                pricing_version = img_pricing.pricing_version
                gen_max = self._pricing.calculate_max_operation_cost(
                    img_pricing,
                    image_count=variation_count,
                )
                analysis_max = Decimal("0.000000")
                if not has_compatible_analysis and self._settings.ai_vision_provider and self._settings.ai_vision_model:
                    vis_pricing = self._pricing.require_active_pricing(
                        provider=self._settings.ai_vision_provider,
                        model=self._settings.ai_vision_model,
                        operation_type="room_analysis",
                        at=now,
                    )
                    analysis_max = self._pricing.calculate_max_operation_cost(
                        vis_pricing,
                        image_count=0,
                        max_input_tokens=3000,
                        max_output_tokens=1200,
                    )
                max_reserve = quantize_money(gen_max + analysis_max)
                expected_cost = max_reserve
            except AIPricingUnavailableError:
                if require_verified_pricing:
                    reasons.append("Verified provider pricing is not configured yet.")

        credits_req = (
            policy.credits_per_design * variation_count
            if (credits and credits.credits_enabled)
            else 0
        )
        return GenerationEstimateResponse(
            eligible=len(reasons) == 0,
            variation_mode=variation_mode,
            requested_count=variation_count,
            reuses_compatible_analysis=has_compatible_analysis,
            estimated_credits_required=credits_req,
            credits_enabled=bool(credits and credits.credits_enabled),
            pricing_version=pricing_version,
            estimate_currency=currency,
            expected_cost_estimate=expected_cost,
            conservative_max_reservation=max_reserve,
            estimate_disclaimer=(
                "Estimates are non-binding server projections; actual provider billing depends on verified usage."
            ),
            restriction_reasons=reasons,
            next_daily_reset_utc=next_day,
            next_monthly_reset_utc=next_month,
        )


class SpendingReservationService:
    """Thread-safe durable reservation manager modeling parent/child allocation without double counting."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._reservations: dict[UUID, SpendingReservationRecord] = {}
        self._by_operation_id: dict[UUID, UUID] = {}

    def reserve(
        self,
        *,
        user_id: UUID,
        generation_request_id: UUID,
        operation_id: UUID | None,
        parent_reservation_id: UUID | None,
        pricing_version_id: UUID | None,
        policy_version_id: UUID | None,
        currency: str,
        reserved_amount: Decimal,
        ttl_seconds: int = 900,
    ) -> tuple[SpendingReservationRecord, bool]:
        amt = quantize_money(reserved_amount)
        if amt < Decimal("0"):
            raise ValueError("Reserved amount must be non-negative.")
        with self._lock:
            if operation_id is not None and operation_id in self._by_operation_id:
                return self._reservations[self._by_operation_id[operation_id]], False
            now = datetime.now(UTC)
            rec = SpendingReservationRecord(
                id=uuid4(),
                user_id=user_id,
                generation_request_id=generation_request_id,
                operation_id=operation_id,
                parent_reservation_id=parent_reservation_id,
                pricing_version_id=pricing_version_id,
                policy_version_id=policy_version_id,
                currency=currency.upper(),
                reserved_amount=amt,
                reservation_status="reserved",
                expires_at=now + timedelta(seconds=max(60, ttl_seconds)),
                created_at=now,
            )
            self._reservations[rec.id] = rec
            if operation_id is not None:
                self._by_operation_id[operation_id] = rec.id
            return rec, True

    def total_outstanding(self, *, currency: str) -> Decimal:
        """Sums only leaf/top-level unallocated reservations to prevent parent+child double-counting."""
        curr = currency.upper()
        with self._lock:
            parents_with_children = {
                r.parent_reservation_id
                for r in self._reservations.values()
                if r.parent_reservation_id is not None
            }
            total = Decimal("0.000000")
            for rec in self._reservations.values():
                if rec.currency != curr:
                    continue
                if rec.id in parents_with_children:
                    continue
                if rec.reservation_status in {"reserved", "partially_settled", "reconciliation_required"}:
                    total += rec.reserved_amount
            return quantize_money(total)

    def get(self, reservation_id: UUID) -> SpendingReservationRecord | None:
        with self._lock:
            return self._reservations.get(reservation_id)

    def update(self, record: SpendingReservationRecord) -> None:
        with self._lock:
            self._reservations[record.id] = record


class UsageReconciliationService:
    """Idempotent reservation settlement preserving overages and unresolved liabilities."""

    def __init__(self, reservations: SpendingReservationService) -> None:
        self._reservations = reservations

    def reconcile_operation(
        self,
        *,
        reservation_id: UUID,
        outcome: Literal[
            "succeeded",
            "failed_pre_dispatch",
            "failed_billable",
            "cancelled_pre_dispatch",
            "outcome_uncertain",
        ],
        actual_cost: Decimal | None = None,
    ) -> tuple[SpendingReservationRecord, bool]:
        """Reconciles a reservation cleanly; never drops overages or releases uncertain outcomes."""
        rec = self._reservations.get(reservation_id)
        if rec is None:
            raise ValueError(f"Reservation {reservation_id} was not found.")
        if rec.reservation_status in {"settled", "released"}:
            return rec, False

        now = datetime.now(UTC)
        if outcome == "outcome_uncertain":
            updated = rec.model_copy(
                update={"reservation_status": "reconciliation_required"}
            )
            self._reservations.update(updated)
            return updated, True

        if outcome in {"failed_pre_dispatch", "cancelled_pre_dispatch"}:
            updated = rec.model_copy(
                update={
                    "reservation_status": "released",
                    "reconciled_amount": Decimal("0.000000"),
                    "overage_amount": Decimal("0.000000"),
                    "settled_at": now,
                }
            )
            self._reservations.update(updated)
            return updated, True

        if actual_cost is None:
            # Unknown billed cost -> preserve liability cleanly instead of inventing $0!
            updated = rec.model_copy(
                update={"reservation_status": "reconciliation_required"}
            )
            self._reservations.update(updated)
            return updated, True

        cost_q = quantize_money(actual_cost)
        if cost_q < Decimal("0"):
            raise ValueError("Actual cost cannot be negative.")
        overage = quantize_money(max(Decimal("0.000000"), cost_q - rec.reserved_amount))
        final_status: ReservationStatus = "settled"
        updated = rec.model_copy(
            update={
                "reservation_status": final_status,
                "reconciled_amount": cost_q,
                "overage_amount": overage,
                "settled_at": now,
            }
        )
        self._reservations.update(updated)
        return updated, True


class AIRateLimitService:
    """Layered transient sliding-window limiter (Redis-compatible; never bypasses DB quotas)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._buckets: dict[str, deque[float]] = {}

    def check_and_record(
        self,
        *,
        scope_key: str,
        limit: int,
        window_seconds: int = 60,
    ) -> None:
        now = time.monotonic()
        cutoff = now - float(window_seconds)
        with self._lock:
            dq = self._buckets.setdefault(scope_key, deque())
            while dq and dq[0] <= cutoff:
                dq.popleft()
            if len(dq) >= max(1, limit):
                retry_after = max(1, int(window_seconds - (now - dq[0])) + 1)
                raise AIRateLimitedHttpError(retry_after_seconds=retry_after)
            dq.append(now)


class AICostMonitoringService:
    """Deduplicated threshold alerts (50/80/90/100%) and honest administrative monitoring snapshots."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._alerts: dict[str, SpendingAlertRecord] = {}

    def evaluate_budget_alerts(
        self,
        *,
        window_scope: str,
        budget_limit: Decimal,
        total_committed: Decimal,
    ) -> list[SpendingAlertRecord]:
        limit_q = quantize_money(budget_limit)
        if limit_q <= Decimal("0"):
            return []
        pct = (quantize_money(total_committed) / limit_q) * Decimal("100")
        created: list[SpendingAlertRecord] = []
        with self._lock:
            for threshold in ALERT_THRESHOLDS:
                if pct >= Decimal(threshold):
                    key = f"budget:{window_scope}:{threshold}"
                    if key in self._alerts:
                        continue
                    severity: AlertSeverity = (
                        "critical" if threshold >= 90 else ("warning" if threshold >= 80 else "info")
                    )
                    alert = SpendingAlertRecord(
                        alert_key=key,
                        alert_type="budget_threshold_reached",
                        severity=severity,
                        threshold_pct=threshold,
                        window_scope=window_scope,
                        summary=f"AI budget for {window_scope} reached {threshold}% threshold.",
                        created_at=datetime.now(UTC),
                    )
                    self._alerts[key] = alert
                    created.append(alert)
        return created

    def build_monitoring_snapshot(
        self,
        *,
        currency: str,
        daily_spend: Decimal,
        monthly_spend: Decimal,
        outstanding_reservations: Decimal,
        unresolved_spend: Decimal,
        monthly_budget_limit: Decimal | None,
        total_requests: int,
        requested_designs: int,
        available_designs: int,
        failed_ops: int,
        cancelled_ops: int,
        quota_rejections: int,
        spending_rejections: int,
        reconciliation_backlog: int,
        confirmed_billed_count: int,
        estimated_cost_count: int,
        emergency_ai_disabled: bool,
    ) -> AdminCostMonitoringSnapshot:
        m_spend = quantize_money(monthly_spend)
        avg_cost = (
            quantize_money(m_spend / Decimal(available_designs))
            if available_designs > 0
            else None
        )
        avail_budget = (
            quantize_money(
                max(
                    Decimal("0.000000"),
                    quantize_money(monthly_budget_limit)
                    - m_spend
                    - quantize_money(outstanding_reservations)
                    - quantize_money(unresolved_spend),
                )
            )
            if monthly_budget_limit is not None
            else None
        )
        with self._lock:
            alerts = list(self._alerts.values())
        return AdminCostMonitoringSnapshot(
            currency=currency.upper(),
            daily_accounted_spend=quantize_money(daily_spend),
            monthly_accounted_spend=m_spend,
            outstanding_reservations=quantize_money(outstanding_reservations),
            unresolved_provider_expenditure=quantize_money(unresolved_spend),
            available_authorized_budget=avail_budget,
            total_generation_requests=total_requests,
            requested_designs=requested_designs,
            available_generated_designs=available_designs,
            failed_operations=failed_ops,
            cancelled_operations=cancelled_ops,
            quota_rejection_count=quota_rejections,
            spending_rejection_count=spending_rejections,
            reconciliation_backlog=reconciliation_backlog,
            average_cost_per_available_design=avg_cost,
            confirmed_billed_count=confirmed_billed_count,
            estimated_cost_count=estimated_cost_count,
            emergency_ai_disabled=emergency_ai_disabled,
            alerts=alerts,
        )
