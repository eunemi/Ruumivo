"""Authenticated user-scoped AI usage, quota, credit, estimate & fail-closed admin endpoints."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Request, Response, status
from supabase import AsyncClient

from app.core.config import Settings, get_settings
from app.core.errors import ErrorResponse, ProjectNotFoundError, RoomNotFoundError
from app.core.logging import get_logger
from app.dependencies.admin import require_ai_admin
from app.dependencies.auth import get_current_user
from app.dependencies.database import get_user_supabase_client
from app.repositories.projects import ProjectRepository
from app.repositories.rooms import RoomRepository
from app.schemas.ai_cost_controls import (
    AdminCostMonitoringSnapshot,
    CreditAccountSummary,
    GenerationEstimateRequest,
    GenerationEstimateResponse,
    UserQuotaSummaryResponse,
    UserUsageSummaryResponse,
)
from app.schemas.auth import AuthenticatedUser
from app.services.ai_cost_controls import (
    AIPricingService,
    QuotaService,
    SpendingAuthorizationService,
    build_default_dev_quota_policy,
    current_utc_windows,
)

router = APIRouter(tags=["ai-cost-controls"])
_logger = get_logger("ruumivo.api.ai_usage")

_COMMON_ERRORS: dict[int | str, dict[str, Any]] = {
    status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse, "description": "Authentication required."},
    status.HTTP_403_FORBIDDEN: {"model": ErrorResponse, "description": "Not authorized."},
    status.HTTP_404_NOT_FOUND: {"model": ErrorResponse, "description": "Resource not found."},
}


def _apply_no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Pragma"] = "no-cache"


async def _load_user_quota_counts(
    db_client: AsyncClient,
    *,
    user_id: UUID,
    now: datetime,
) -> tuple[int, int, int, int, int, int, int]:
    """Reads user-scoped RLS rows to compute UTC day/month counts & active jobs cleanly."""
    day_start, _, month_start, _ = current_utc_windows(now)
    day_str = day_start.date().isoformat()
    month_str = month_start.date().isoformat()

    day_req = 0
    day_designs = 0
    month_designs = 0
    try:
        q_resp = await (
            db_client.table("ai_quota_usage")
            .select("window_type, window_start, requests_used, designs_used, reserved_requests, reserved_designs")
            .eq("user_id", str(user_id))
            .execute()
        )
        rows = q_resp.data if isinstance(q_resp.data, list) else []
        for r in rows:
            if not isinstance(r, dict):
                continue
            if r.get("window_type") == "day_utc" and str(r.get("window_start")) == day_str:
                day_req = int(r.get("requests_used") or 0) + int(r.get("reserved_requests") or 0)
                day_designs = int(r.get("designs_used") or 0) + int(r.get("reserved_designs") or 0)
            if r.get("window_type") == "month_utc" and str(r.get("window_start")) == month_str:
                month_designs = int(r.get("designs_used") or 0) + int(r.get("reserved_designs") or 0)
    except Exception as exc:
        _logger.warning("Unable to read ai_quota_usage (err=%s)", type(exc).__name__)

    pending = 0
    concurrent = 0
    try:
        j_resp = await (
            db_client.table("background_jobs")
            .select("status")
            .eq("user_id", str(user_id))
            .eq("job_type", "generate_room_design")
            .execute()
        )
        j_rows = j_resp.data if isinstance(j_resp.data, list) else []
        for j in j_rows:
            if not isinstance(j, dict):
                continue
            st = j.get("status")
            if st in {"queued", "retrying"}:
                pending += 1
            elif st == "running":
                concurrent += 1
    except Exception as exc:
        _logger.warning("Unable to read background_jobs for quota summary (err=%s)", type(exc).__name__)

    avail_credits = 0
    res_credits = 0
    try:
        c_resp = await (
            db_client.table("ai_credit_accounts")
            .select("available_credits, reserved_credits")
            .eq("user_id", str(user_id))
            .limit(1)
            .execute()
        )
        c_rows = c_resp.data if isinstance(c_resp.data, list) else []
        if c_rows and isinstance(c_rows[0], dict):
            avail_credits = int(c_rows[0].get("available_credits") or 0)
            res_credits = int(c_rows[0].get("reserved_credits") or 0)
    except Exception as exc:
        _logger.warning("Unable to read ai_credit_accounts for quota summary (err=%s)", type(exc).__name__)

    return day_req, day_designs, month_designs, pending, concurrent, avail_credits, res_credits


@router.get(
    "/ai/quotas/me",
    response_model=UserQuotaSummaryResponse,
    status_code=status.HTTP_200_OK,
    summary="Get authenticated user's AI generation quota allowance and UTC reset windows",
    responses=_COMMON_ERRORS,
)
async def get_my_ai_quotas(
    request: Request,
    response: Response,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    db_client: Annotated[AsyncClient, Depends(get_user_supabase_client)],
) -> UserQuotaSummaryResponse:
    _apply_no_store(response)
    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    policy = build_default_dev_quota_policy(settings)
    now = datetime.now(UTC)
    day_req, day_des, mon_des, pending, concurrent, avail_cr, res_cr = await _load_user_quota_counts(
        db_client, user_id=current_user.user_id, now=now
    )
    credits = CreditAccountSummary(
        credits_enabled=settings.ai_credits_enabled,
        available_credits=avail_cr,
        reserved_credits=res_cr,
    )
    return QuotaService().evaluate_quota(
        policy=policy,
        daily_requests_used=day_req,
        daily_designs_used=day_des,
        monthly_designs_used=mon_des,
        pending_groups=pending,
        concurrent_groups=concurrent,
        requested_count=1,
        credits=credits,
        emergency_disabled=settings.ai_generation_emergency_disable,
        now=now,
    )


@router.get(
    "/ai/credits/me",
    response_model=CreditAccountSummary,
    status_code=status.HTTP_200_OK,
    summary="Get authenticated user's internal non-monetary generation credit balance",
    responses=_COMMON_ERRORS,
)
async def get_my_ai_credits(
    request: Request,
    response: Response,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    db_client: Annotated[AsyncClient, Depends(get_user_supabase_client)],
) -> CreditAccountSummary:
    _apply_no_store(response)
    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    avail = 0
    reserved = 0
    lifetime = 0
    try:
        c_resp = await (
            db_client.table("ai_credit_accounts")
            .select("available_credits, reserved_credits, lifetime_granted")
            .eq("user_id", str(current_user.user_id))
            .limit(1)
            .execute()
        )
        rows = c_resp.data if isinstance(c_resp.data, list) else []
        if rows and isinstance(rows[0], dict):
            avail = int(rows[0].get("available_credits") or 0)
            reserved = int(rows[0].get("reserved_credits") or 0)
            lifetime = int(rows[0].get("lifetime_granted") or 0)
    except Exception as exc:
        _logger.warning("Unable to read ai_credit_accounts (err=%s)", type(exc).__name__)
    return CreditAccountSummary(
        credits_enabled=settings.ai_credits_enabled,
        available_credits=avail,
        reserved_credits=reserved,
        lifetime_granted=lifetime,
    )


@router.get(
    "/ai/usage/me",
    response_model=UserUsageSummaryResponse,
    status_code=status.HTTP_200_OK,
    summary="Get authenticated user's own AI operation counts (no global budgets or vendor costs)",
    responses=_COMMON_ERRORS,
)
async def get_my_ai_usage(
    response: Response,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    db_client: Annotated[AsyncClient, Depends(get_user_supabase_client)],
) -> UserUsageSummaryResponse:
    _apply_no_store(response)
    now = datetime.now(UTC)
    day_start, _, month_start, _ = current_utc_windows(now)
    ops_today = 0
    ops_month = 0
    succ_month = 0
    fail_month = 0
    cancel_month = 0
    unresolved = 0
    try:
        resp = await (
            db_client.table("ai_provider_operations")
            .select("submission_state, outcome_certainty, created_at")
            .eq("user_id", str(current_user.user_id))
            .execute()
        )
        rows = resp.data if isinstance(resp.data, list) else []
        for r in rows:
            if not isinstance(r, dict):
                continue
            state = str(r.get("submission_state") or "")
            if state in {"reserved", "submitted", "outcome_uncertain"} or r.get("outcome_certainty") == "uncertain":
                unresolved += 1
            raw_ts = r.get("created_at")
            if not raw_ts:
                continue
            created = datetime.fromisoformat(str(raw_ts).replace("Z", "+00:00"))
            if created >= month_start:
                ops_month += 1
                if state == "succeeded":
                    succ_month += 1
                elif state == "failed_definitive":
                    fail_month += 1
                elif state == "cancelled_before_submit":
                    cancel_month += 1
            if created >= day_start:
                ops_today += 1
    except Exception as exc:
        _logger.warning("Unable to read ai_provider_operations for usage summary (err=%s)", type(exc).__name__)
    return UserUsageSummaryResponse(
        period_daily_start_utc=day_start.date().isoformat(),
        period_monthly_start_utc=month_start.date().isoformat(),
        total_operations_today=ops_today,
        total_operations_month=ops_month,
        succeeded_operations_month=succ_month,
        failed_operations_month=fail_month,
        cancelled_operations_month=cancel_month,
        unresolved_operations=unresolved,
    )


@router.post(
    "/projects/{project_id}/rooms/{room_id}/generations/estimate",
    response_model=GenerationEstimateResponse,
    status_code=status.HTTP_200_OK,
    summary="Compute server-side eligibility, credit requirement, and non-binding estimate",
    responses=_COMMON_ERRORS,
)
async def estimate_room_generation(
    project_id: Annotated[UUID, Path(description="Parent project UUID.")],
    room_id: Annotated[UUID, Path(description="Target room UUID.")],
    payload: GenerationEstimateRequest,
    request: Request,
    response: Response,
    current_user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    db_client: Annotated[AsyncClient, Depends(get_user_supabase_client)],
) -> GenerationEstimateResponse:
    _apply_no_store(response)
    project = await ProjectRepository(db_client).get_project_by_id(
        user_id=current_user.user_id,
        project_id=project_id,
    )
    if project is None:
        raise ProjectNotFoundError()
    room = await RoomRepository(db_client).get_room_by_id(
        project_id=project_id,
        room_id=room_id,
    )
    if room is None:
        raise RoomNotFoundError()

    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    policy = build_default_dev_quota_policy(settings)
    now = datetime.now(UTC)
    day_req, day_des, mon_des, pending, concurrent, avail_cr, res_cr = await _load_user_quota_counts(
        db_client, user_id=current_user.user_id, now=now
    )
    auth_svc = SpendingAuthorizationService(
        settings=settings,
        pricing_service=AIPricingService([]),
    )
    credits = CreditAccountSummary(
        credits_enabled=settings.ai_credits_enabled,
        available_credits=avail_cr,
        reserved_credits=res_cr,
    )
    return auth_svc.build_generation_estimate(
        policy=policy,
        variation_mode=payload.variation_mode,
        variation_count=payload.variation_count,
        has_compatible_analysis=payload.has_compatible_analysis,
        daily_requests_used=day_req,
        daily_designs_used=day_des,
        monthly_designs_used=mon_des,
        pending_groups=pending,
        concurrent_groups=concurrent,
        credits=credits,
        require_verified_pricing=False,
        now=now,
    )


@router.get(
    "/admin/ai-usage",
    response_model=AdminCostMonitoringSnapshot,
    status_code=status.HTTP_200_OK,
    summary="Disabled fail-closed admin AI cost monitoring endpoint (pending RBAC setup)",
    responses=_COMMON_ERRORS,
)
async def get_admin_ai_usage(
    response: Response,
    _admin: Annotated[AuthenticatedUser, Depends(require_ai_admin)],
) -> AdminCostMonitoringSnapshot:
    """Unreachable until a verified server-side admin RBAC system replaces fail-closed guard."""
    _apply_no_store(response)
    return AdminCostMonitoringSnapshot()
