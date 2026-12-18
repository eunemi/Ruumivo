"""Stateful mock backend uniting background_jobs, workflows, spending ceilings, and private Storage."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
import json
import threading
from typing import Any
from urllib.parse import parse_qs
import uuid

import httpx

from tests.job_fixtures import _serialize_job_row
from tests.persistence_fixtures import MockAIPersistenceSupabaseBackend
from tests.room_fixtures import (
    DEFAULT_ACTIVE_STYLE_ALT_ID,
    DEFAULT_ACTIVE_STYLE_ID,
    DEFAULT_INACTIVE_STYLE_ID,
)

_WORKFLOW_RPCS = frozenset(
    {
        "create_generation_submission_atomic",
        "create_variation_generation_submission_atomic",
        "update_generation_variation_state",
        "reserve_ai_variation_provider_operation",
        "finalize_variation_group_workflow",
        "sync_cancelled_generation_variations",
        "advance_generation_workflow_stage",
        "finalize_generation_workflow",
        "reserve_ai_provider_operation",
        "mark_ai_provider_operation_submitted",
        "finalize_ai_provider_operation",
        "find_undispatched_generation_jobs",
        # background_jobs RPCs
        "mark_background_job_dispatched",
        "mark_background_job_dispatch_failed",
        "request_cancel_background_job",
        "claim_background_job_attempt",
        "update_background_job_progress",
        "complete_background_job_attempt",
        "acknowledge_background_job_cancelled",
        "fail_or_retry_background_job",
        "recover_stale_background_jobs",
    }
)

_WORKFLOW_TABLES = frozenset(
    {
        "background_jobs",
        "design_generation_workflows",
        "design_generation_variations",
        "ai_spending_ceilings",
        "ai_provider_operations",
    }
)


class MockWorkflowSupabaseBackend(MockAIPersistenceSupabaseBackend):
    """Simulates PART 11.8 jobs + PART 12.7 persistence + PART 12.8 workflow/ceiling RPCs & RLS."""

    def __init__(self, keypair: Any) -> None:
        super().__init__(keypair)
        self.background_jobs: dict[str, dict[str, Any]] = {}
        self.design_generation_workflows: dict[str, dict[str, Any]] = {}
        self.design_generation_variations: dict[str, dict[str, Any]] = {}
        self.ai_spending_ceilings: dict[str, dict[str, Any]] = {}
        self.ai_provider_operations: dict[str, dict[str, Any]] = {}
        self._wf_lock = threading.RLock()

        # Enrich style catalog rows to satisfy CatalogStyleRecord validation
        self.styles[DEFAULT_ACTIVE_STYLE_ID].update(
            {
                "description": "Clean contemporary silhouettes paired with warm teakwood and brass.",
                "category": "Indian",
            }
        )
        self.styles[DEFAULT_ACTIVE_STYLE_ALT_ID].update(
            {
                "description": "Warm Japanese minimalism fused with calm Scandinavian utility.",
                "category": "International",
            }
        )
        self.styles[DEFAULT_INACTIVE_STYLE_ID].update(
            {
                "description": "Inactive retired catalog style kept for historical checks.",
                "category": "Aesthetic",
            }
        )

    def seed_spending_ceiling(
        self,
        *,
        user_id: str | None,
        max_operations: int = 10,
        max_concurrent_jobs: int = 2,
        max_total_cost_usd: Decimal = Decimal("1.000000"),
        emergency_disabled: bool = False,
        expires_at: datetime | None = None,
    ) -> dict[str, Any]:
        scope_key = f"user:{user_id}" if user_id else "global"
        now = self._utcnow()
        row = {
            "scope_key": scope_key,
            "user_id": user_id,
            "max_operations": max_operations,
            "used_operations": 0,
            "max_concurrent_jobs": max_concurrent_jobs,
            "max_total_cost_usd": str(max_total_cost_usd),
            "reserved_cost_usd": "0.000000",
            "spent_cost_usd": "0.000000",
            "emergency_disabled": emergency_disabled,
            "approved_by": "test-harness",
            "authorization_reference": "TEST-CEILING-001",
            "expires_at": expires_at.isoformat() if expires_at else None,
            "created_at": now,
            "updated_at": now,
        }
        self.ai_spending_ceilings[scope_key] = row
        return row

    async def handle_request(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path

        # Support RoomImageStorageGateway.read_room_image_bytes -> GET /storage/v1/object/room-originals/...
        if (
            request.method.upper() == "GET"
            and path.startswith("/storage/v1/object/room-originals/")
        ):
            if not self._is_admin_secret_request(request):
                return httpx.Response(403, json={"code": "42501", "message": "Denied"})
            obj_path = path.split("/storage/v1/object/room-originals/", 1)[1]
            stored = self.storage_objects.get(obj_path)
            if stored is None:
                return httpx.Response(404, json={"statusCode": "404", "error": "not_found"})
            return httpx.Response(
                200,
                content=stored["bytes"],
                headers={"Content-Type": stored.get("content_type", "image/jpeg")},
            )

        if path.startswith("/rest/v1/rpc/"):
            rpc_name = path.rsplit("/", 1)[-1]
            if rpc_name in _WORKFLOW_RPCS:
                if not self._is_admin_secret_request(request):
                    return httpx.Response(
                        403,
                        json={"code": "42501", "message": f"permission denied for function {rpc_name}"},
                    )
                payload = json.loads(request.content.decode("utf-8")) if request.content else {}
                return self._dispatch_workflow_rpc(rpc_name, payload)

        for table_name in _WORKFLOW_TABLES:
            if path.endswith(f"/rest/v1/{table_name}"):
                return self._handle_workflow_table(request, table_name)

        # Allow trusted worker service_role SELECT reads on projects & rooms (matches real Supabase RLS bypass).
        if request.method.upper() == "GET" and self._is_admin_secret_request(request):
            if path.endswith("/rest/v1/projects"):
                return self._handle_admin_simple_select(request, self.projects)
            if path.endswith("/rest/v1/rooms"):
                return self._handle_admin_simple_select(request, self.rooms)

        return await super().handle_request(request)

    def _handle_admin_simple_select(
        self,
        request: httpx.Request,
        rows_map: dict[str, dict[str, Any]],
    ) -> httpx.Response:
        rows = list(rows_map.values())
        raw_query = (
            request.url.query.decode("utf-8")
            if isinstance(request.url.query, bytes)
            else str(request.url.query)
        )
        qs = parse_qs(raw_query)
        for key, vals in qs.items():
            if key in {"select", "order", "limit"}:
                continue
            val = vals[0]
            if val.startswith("eq."):
                rows = [r for r in rows if str(r.get(key)) == val[3:]]
        if "limit" in qs:
            rows = rows[: int(qs["limit"][0])]
        return httpx.Response(200, json=rows)

    def _handle_workflow_table(self, request: httpx.Request, table_name: str) -> httpx.Response:
        is_admin = self._is_admin_secret_request(request)
        if not is_admin:
            user_id = self._caller_uid(request)
            if not user_id:
                return httpx.Response(401, json={"code": "PGRST301", "message": "Unauthorized"})
            if table_name == "ai_spending_ceilings" or request.method.upper() != "GET":
                return httpx.Response(403, json={"code": "42501", "message": f"denied for {table_name}"})
        else:
            user_id = None

        rows_map: dict[str, dict[str, Any]] = getattr(self, table_name)
        rows = list(rows_map.values())
        if user_id is not None:
            rows = [r for r in rows if str(r.get("user_id")) == user_id]

        raw_query = (
            request.url.query.decode("utf-8")
            if isinstance(request.url.query, bytes)
            else str(request.url.query)
        )
        qs = parse_qs(raw_query)
        for key, vals in qs.items():
            if key in {"select", "order", "limit"}:
                continue
            val = vals[0]
            if val.startswith("eq."):
                target = val[3:]
                if target in {"true", "false"}:
                    rows = [r for r in rows if r.get(key) is (target == "true")]
                else:
                    rows = [r for r in rows if str(r.get(key)) == target]
            elif val == "is.null":
                rows = [r for r in rows if r.get(key) is None]

        if "order" in qs:
            field, _, direction = qs["order"][0].partition(".")
            rows.sort(key=lambda r: str(r.get(field) or ""), reverse=(direction == "desc"))
        if "limit" in qs:
            rows = rows[: int(qs["limit"][0])]
        if table_name == "background_jobs" and not is_admin:
            rows = [_serialize_job_row(r) for r in rows]
        return httpx.Response(200, json=rows)

    def _find_ceiling(self, user_id: str) -> dict[str, Any] | None:
        c = self.ai_spending_ceilings.get(f"user:{user_id}")
        if c is not None:
            return c
        return self.ai_spending_ceilings.get("global")

    def _ceiling_allows(
        self,
        ceiling: dict[str, Any] | None,
        *,
        add_cost: Decimal,
        add_ops: int = 1,
    ) -> bool:
        if ceiling is None or ceiling["emergency_disabled"]:
            return False
        exp = ceiling.get("expires_at")
        if exp and datetime.fromisoformat(exp) <= datetime.now(UTC):
            return False
        if (int(ceiling["used_operations"]) + max(add_ops, 0)) > int(ceiling["max_operations"]):
            return False
        reserved = Decimal(str(ceiling["reserved_cost_usd"]))
        spent = Decimal(str(ceiling["spent_cost_usd"]))
        cap = Decimal(str(ceiling["max_total_cost_usd"]))
        return (reserved + spent + max(add_cost, Decimal("0"))) <= cap

    def _dispatch_workflow_rpc(self, rpc_name: str, payload: dict[str, Any]) -> httpx.Response:
        with self._wf_lock:
            now = self._utcnow()

            if rpc_name == "create_variation_generation_submission_atomic":
                uid = str(payload["p_user_id"])
                pid = str(payload["p_project_id"])
                rid = str(payload["p_room_id"])
                vid = str(payload["p_room_image_version_id"])
                idem = str(payload["p_idempotency_key"])
                fp = str(payload["p_request_fingerprint"])
                var_mode = str(payload.get("p_variation_mode") or "single")
                req_count = int(payload.get("p_requested_output_count") or 1)
                raw_vars = list(payload.get("p_variations") or [])

                if var_mode not in {"single", "same_style", "different_styles"} or not (1 <= req_count <= 4) or len(raw_vars) != req_count:
                    return httpx.Response(200, json={"outcome": "invalid_argument"})

                existing = next(
                    (
                        r
                        for r in self.design_generation_requests.values()
                        if r["user_id"] == uid and r["idempotency_key"] == idem
                    ),
                    None,
                )
                if existing is not None:
                    if existing["request_fingerprint"] == fp:
                        job = self.background_jobs[existing["background_job_id"]]
                        wf = self.design_generation_workflows[existing["id"]]
                        existing_vars = sorted(
                            [v for v in self.design_generation_variations.values() if v["generation_request_id"] == existing["id"]],
                            key=lambda v: int(v["variation_index"]),
                        )
                        return httpx.Response(
                            200,
                            json={
                                "outcome": "idempotent_hit",
                                "request": existing,
                                "job": _serialize_job_row(job),
                                "workflow": wf,
                                "variations": existing_vars,
                            },
                        )
                    return httpx.Response(200, json={"outcome": "idempotency_conflict"})

                proj = self.projects.get(pid)
                if not proj or proj["user_id"] != uid:
                    return httpx.Response(200, json={"outcome": "not_found"})
                if proj["status"] == "archived":
                    return httpx.Response(200, json={"outcome": "project_archived"})
                riv = self.room_image_versions.get(vid)
                if not riv or riv["room_id"] != rid or riv["project_id"] != pid or riv["user_id"] != uid:
                    return httpx.Response(200, json={"outcome": "not_found"})
                if riv["deleted_at"] is not None:
                    return httpx.Response(200, json={"outcome": "version_deleted"})

                active_cnt = sum(
                    1
                    for j in self.background_jobs.values()
                    if j["user_id"] == uid
                    and j["job_type"] == "generate_room_design"
                    and j["status"] in {"queued", "running", "retrying"}
                )
                max_pending = max(int(payload.get("p_max_pending_per_user") or 1), 1)
                if active_cnt >= max_pending:
                    return httpx.Response(200, json={"outcome": "limit_exceeded"})

                if bool(payload.get("p_enforce_spending_ceiling", True)):
                    ceiling = self._find_ceiling(uid)
                    est = Decimal(str(payload.get("p_estimated_total_cost_usd") or "0"))
                    planned_ops = max(int(payload.get("p_planned_billable_ops") or 1), 1)
                    if not self._ceiling_allows(ceiling, add_cost=est, add_ops=planned_ops):
                        return httpx.Response(200, json={"outcome": "budget_exceeded"})
                    assert ceiling is not None
                    if active_cnt >= int(ceiling["max_concurrent_jobs"]):
                        return httpx.Response(200, json={"outcome": "limit_exceeded"})

                gen_id = str(uuid.uuid4())
                job_id = str(uuid.uuid4())
                job_row = {
                    "id": job_id,
                    "user_id": uid,
                    "project_id": pid,
                    "room_id": rid,
                    "job_type": "generate_room_design",
                    "status": "queued",
                    "progress": None,
                    "attempt_count": 0,
                    "max_retries": 0,
                    "idempotency_key": idem,
                    "request_fingerprint": fp,
                    "payload": {"generation_id": gen_id, "room_image_version_id": vid},
                    "result_summary": None,
                    "error_code": None,
                    "enqueue_state": "pending_enqueue",
                    "cancel_requested": False,
                    "cancel_requested_at": None,
                    "lease_token": None,
                    "lease_expires_at": None,
                    "next_retry_at": None,
                    "created_at": now,
                    "updated_at": now,
                    "started_at": None,
                    "completed_at": None,
                }
                req_row = {
                    "id": gen_id,
                    "user_id": uid,
                    "project_id": pid,
                    "room_id": rid,
                    "room_image_version_id": vid,
                    "room_analysis_id": None,
                    "background_job_id": job_id,
                    "interior_style_id": payload.get("p_interior_style_id"),
                    "variation_mode": var_mode,
                    "provider": payload["p_provider"],
                    "model": payload["p_model"],
                    "preference_snapshot": payload["p_preference_snapshot"],
                    "design_plan_snapshot": payload["p_design_plan_snapshot"],
                    "prompt_template_version": payload["p_prompt_template_version"],
                    "style_definition_version": payload["p_style_definition_version"],
                    "prompt_package_schema_version": payload["p_prompt_package_schema_version"],
                    "generation_policy_version": payload["p_generation_policy_version"],
                    "prompt_fingerprint": payload["p_prompt_fingerprint"],
                    "requested_output_count": req_count,
                    "idempotency_key": idem,
                    "request_fingerprint": fp,
                    "request_status": "created",
                    "provider_request_id": None,
                    "is_simulated": bool(payload.get("p_is_simulated", False)),
                    "created_at": now,
                    "updated_at": now,
                }
                wf_row = {
                    "generation_request_id": gen_id,
                    "background_job_id": job_id,
                    "user_id": uid,
                    "current_stage": "awaiting_worker",
                    "group_status": "queued",
                    "progress_type": "application_stage_estimate",
                    "stage_started_at": None,
                    "stage_completed_at": None,
                    "stage_history": [],
                    "design_availability": "pending",
                    "available_design_ids": [],
                    "outcome_uncertain": False,
                    "normalized_error_code": None,
                    "user_safe_error_message": None,
                    "compatible_room_analysis_id": None,
                    "consent_policy_version": payload.get("p_consent_policy_version"),
                    "created_at": now,
                    "updated_at": now,
                }
                created_vars: list[dict[str, Any]] = []
                for item in raw_vars:
                    var_id = str(uuid.uuid4())
                    var_row = {
                        "id": var_id,
                        "generation_request_id": gen_id,
                        "user_id": uid,
                        "project_id": pid,
                        "room_id": rid,
                        "room_image_version_id": vid,
                        "variation_index": int(item["variation_index"]),
                        "variation_directive_key": item.get("variation_directive_key") or None,
                        "interior_style_id": item.get("interior_style_id") or None,
                        "preference_snapshot": item.get("preference_snapshot") or {},
                        "design_plan_snapshot": item.get("design_plan_snapshot") or {},
                        "prompt_template_version": item.get("prompt_template_version") or payload["p_prompt_template_version"],
                        "prompt_fingerprint": item.get("prompt_fingerprint") or None,
                        "provider_operation_id": None,
                        "execution_status": "queued",
                        "current_stage": "awaiting_worker",
                        "progress": None,
                        "geometry_validation_status": "not_evaluated",
                        "design_availability": "pending",
                        "design_id": None,
                        "outcome_uncertain": False,
                        "error_code": None,
                        "user_safe_error_message": None,
                        "started_at": None,
                        "completed_at": None,
                        "created_at": now,
                        "updated_at": now,
                    }
                    self.design_generation_variations[var_id] = var_row
                    created_vars.append(var_row)
                self.background_jobs[job_id] = job_row
                self.design_generation_requests[gen_id] = req_row
                self.design_generation_workflows[gen_id] = wf_row
                return httpx.Response(
                    200,
                    json={
                        "outcome": "created",
                        "request": req_row,
                        "job": _serialize_job_row(job_row),
                        "workflow": wf_row,
                        "variations": created_vars,
                    },
                )

            if rpc_name == "update_generation_variation_state":
                job = self.background_jobs.get(str(payload["p_job_id"]))
                if not job or job["status"] != "running" or job.get("lease_token") != str(payload["p_lease_token"]):
                    return httpx.Response(200, json={"outcome": "stale_lease", "cancel_requested": False})
                var = self.design_generation_variations.get(str(payload["p_variation_id"]))
                if not var:
                    return httpx.Response(200, json={"outcome": "not_found", "cancel_requested": bool(job["cancel_requested"])})
                exec_status = str(payload["p_execution_status"])
                var["execution_status"] = exec_status
                var["current_stage"] = payload["p_current_stage"]
                if payload.get("p_progress") is not None:
                    var["progress"] = int(payload["p_progress"])
                if payload.get("p_geometry_validation_status") is not None:
                    var["geometry_validation_status"] = payload["p_geometry_validation_status"]
                if payload.get("p_design_availability") is not None:
                    var["design_availability"] = payload["p_design_availability"]
                if payload.get("p_design_id") is not None:
                    var["design_id"] = payload["p_design_id"]
                if payload.get("p_provider_operation_id") is not None:
                    var["provider_operation_id"] = payload["p_provider_operation_id"]
                if payload.get("p_prompt_fingerprint") is not None:
                    var["prompt_fingerprint"] = payload["p_prompt_fingerprint"]
                if payload.get("p_design_plan_snapshot") is not None:
                    var["design_plan_snapshot"] = payload["p_design_plan_snapshot"]
                if payload.get("p_outcome_uncertain") is not None:
                    var["outcome_uncertain"] = bool(payload["p_outcome_uncertain"])
                var["error_code"] = payload.get("p_error_code")
                var["user_safe_error_message"] = payload.get("p_user_safe_error_message")
                if exec_status == "running" and var["started_at"] is None:
                    var["started_at"] = now
                if exec_status in {"succeeded", "failed", "cancelled"} and var["completed_at"] is None:
                    var["completed_at"] = now
                var["updated_at"] = now
                return httpx.Response(
                    200,
                    json={"outcome": "updated", "cancel_requested": bool(job["cancel_requested"]), "variation": var},
                )

            if rpc_name == "reserve_ai_variation_provider_operation":
                gen_id = str(payload["p_generation_request_id"])
                op_type = str(payload["p_operation_type"])
                eff_idx = 0 if op_type == "room_analysis" else int(payload.get("p_variation_index") or 0)
                existing = next(
                    (
                        o
                        for o in self.ai_provider_operations.values()
                        if o["generation_request_id"] == gen_id
                        and o["operation_type"] == op_type
                        and int(o.get("variation_index", 0)) == eff_idx
                        and o["submission_state"] in {"reserved", "submitted", "succeeded", "outcome_uncertain"}
                    ),
                    None,
                )
                if existing is not None:
                    return httpx.Response(200, json={"outcome": "duplicate_blocked", "operation": existing})
                max_cost = Decimal(str(payload["p_authorized_max_cost_usd"]))
                if bool(payload.get("p_enforce_ceiling", True)):
                    ceiling = self._find_ceiling(str(payload["p_user_id"]))
                    if not self._ceiling_allows(ceiling, add_cost=max_cost):
                        return httpx.Response(200, json={"outcome": "budget_exceeded", "operation": None})
                    assert ceiling is not None
                    ceiling["used_operations"] = int(ceiling["used_operations"]) + 1
                    ceiling["reserved_cost_usd"] = str(Decimal(str(ceiling["reserved_cost_usd"])) + max_cost)
                oid = str(uuid.uuid4())
                row = {
                    "id": oid,
                    "operation_id": str(payload["p_operation_id"]),
                    "attempt_number": int(payload["p_attempt_number"]),
                    "generation_request_id": gen_id,
                    "variation_id": payload.get("p_variation_id"),
                    "variation_index": eff_idx,
                    "user_id": str(payload["p_user_id"]),
                    "operation_type": op_type,
                    "provider": payload["p_provider"],
                    "model": payload["p_model"],
                    "submission_state": "reserved",
                    "provider_request_id": None,
                    "authorized_max_cost_usd": str(max_cost),
                    "estimated_cost_usd": None,
                    "actual_cost_usd": None,
                    "outcome_certainty": "certain",
                    "error_code": None,
                    "is_simulated": bool(payload.get("p_is_simulated", False)),
                    "submitted_at": None,
                    "completed_at": None,
                    "created_at": now,
                    "updated_at": now,
                }
                self.ai_provider_operations[oid] = row
                return httpx.Response(200, json={"outcome": "reserved", "operation": row})

            if rpc_name == "finalize_variation_group_workflow":
                job = self.background_jobs.get(str(payload["p_job_id"]))
                if not job or job["status"] != "running" or job.get("lease_token") != str(payload["p_lease_token"]):
                    return httpx.Response(200, json={"outcome": "stale_lease"})
                wf = self.design_generation_workflows.get(str(payload["p_generation_id"]))
                if not wf:
                    return httpx.Response(200, json={"outcome": "not_found"})
                wf["current_stage"] = payload["p_current_stage"]
                wf["group_status"] = payload["p_group_status"]
                wf["stage_completed_at"] = now
                wf["design_availability"] = payload["p_design_availability"]
                wf["available_design_ids"] = list(payload.get("p_available_design_ids") or [])
                wf["outcome_uncertain"] = bool(payload.get("p_outcome_uncertain", False))
                wf["normalized_error_code"] = payload.get("p_normalized_error_code")
                wf["user_safe_error_message"] = payload.get("p_user_safe_error_message")
                wf["updated_at"] = now
                return httpx.Response(200, json={"outcome": "finalized", "workflow": wf})

            if rpc_name == "sync_cancelled_generation_variations":
                gid = str(payload["p_generation_id"])
                uid = str(payload["p_user_id"])
                updated = 0
                for v in self.design_generation_variations.values():
                    if v["generation_request_id"] == gid and v["user_id"] == uid and v["execution_status"] == "queued":
                        v["execution_status"] = "cancelled"
                        v["design_availability"] = "none"
                        v["error_code"] = "GENERATION_CANCELLED"
                        v["user_safe_error_message"] = "Design generation was cancelled."
                        v["completed_at"] = now
                        updated += 1
                wf = self.design_generation_workflows.get(gid)
                if wf and wf["user_id"] == uid and wf.get("group_status") in {"queued", "running"}:
                    wf["group_status"] = "cancelled"
                    wf["normalized_error_code"] = wf.get("normalized_error_code") or "GENERATION_CANCELLED"
                return httpx.Response(200, json={"outcome": "synced", "updated": updated})

            if rpc_name == "create_generation_submission_atomic":
                uid = str(payload["p_user_id"])
                pid = str(payload["p_project_id"])
                rid = str(payload["p_room_id"])
                vid = str(payload["p_room_image_version_id"])
                idem = str(payload["p_idempotency_key"])
                fp = str(payload["p_request_fingerprint"])

                existing = next(
                    (
                        r
                        for r in self.design_generation_requests.values()
                        if r["user_id"] == uid and r["idempotency_key"] == idem
                    ),
                    None,
                )
                if existing is not None:
                    if existing["request_fingerprint"] == fp:
                        job = self.background_jobs[existing["background_job_id"]]
                        wf = self.design_generation_workflows[existing["id"]]
                        return httpx.Response(
                            200,
                            json={
                                "outcome": "idempotent_hit",
                                "request": existing,
                                "job": _serialize_job_row(job),
                                "workflow": wf,
                            },
                        )
                    return httpx.Response(200, json={"outcome": "idempotency_conflict"})

                proj = self.projects.get(pid)
                if not proj or proj["user_id"] != uid:
                    return httpx.Response(200, json={"outcome": "not_found"})
                if proj["status"] == "archived":
                    return httpx.Response(200, json={"outcome": "project_archived"})
                riv = self.room_image_versions.get(vid)
                if not riv or riv["room_id"] != rid or riv["project_id"] != pid or riv["user_id"] != uid:
                    return httpx.Response(200, json={"outcome": "not_found"})
                if riv["deleted_at"] is not None:
                    return httpx.Response(200, json={"outcome": "version_deleted"})

                active_cnt = sum(
                    1
                    for j in self.background_jobs.values()
                    if j["user_id"] == uid
                    and j["job_type"] == "generate_room_design"
                    and j["status"] in {"queued", "running", "retrying"}
                )
                max_pending = max(int(payload.get("p_max_pending_per_user") or 1), 1)
                if active_cnt >= max_pending:
                    return httpx.Response(200, json={"outcome": "limit_exceeded"})

                if bool(payload.get("p_enforce_spending_ceiling", True)):
                    ceiling = self._find_ceiling(uid)
                    est = Decimal(str(payload.get("p_estimated_total_cost_usd") or "0"))
                    if not self._ceiling_allows(ceiling, add_cost=est):
                        return httpx.Response(200, json={"outcome": "budget_exceeded"})
                    assert ceiling is not None
                    if active_cnt >= int(ceiling["max_concurrent_jobs"]):
                        return httpx.Response(200, json={"outcome": "limit_exceeded"})

                gen_id = str(uuid.uuid4())
                job_id = str(uuid.uuid4())
                job_row = {
                    "id": job_id,
                    "user_id": uid,
                    "project_id": pid,
                    "room_id": rid,
                    "job_type": "generate_room_design",
                    "status": "queued",
                    "progress": None,
                    "attempt_count": 0,
                    "max_retries": 0,
                    "idempotency_key": idem,
                    "request_fingerprint": fp,
                    "payload": {"generation_id": gen_id, "room_image_version_id": vid},
                    "result_summary": None,
                    "error_code": None,
                    "enqueue_state": "pending_enqueue",
                    "cancel_requested": False,
                    "cancel_requested_at": None,
                    "lease_token": None,
                    "lease_expires_at": None,
                    "next_retry_at": None,
                    "created_at": now,
                    "updated_at": now,
                    "started_at": None,
                    "completed_at": None,
                }
                req_row = {
                    "id": gen_id,
                    "user_id": uid,
                    "project_id": pid,
                    "room_id": rid,
                    "room_image_version_id": vid,
                    "room_analysis_id": None,
                    "background_job_id": job_id,
                    "interior_style_id": payload.get("p_interior_style_id"),
                    "provider": payload["p_provider"],
                    "model": payload["p_model"],
                    "preference_snapshot": payload["p_preference_snapshot"],
                    "design_plan_snapshot": payload["p_design_plan_snapshot"],
                    "prompt_template_version": payload["p_prompt_template_version"],
                    "style_definition_version": payload["p_style_definition_version"],
                    "prompt_package_schema_version": payload["p_prompt_package_schema_version"],
                    "generation_policy_version": payload["p_generation_policy_version"],
                    "prompt_fingerprint": payload["p_prompt_fingerprint"],
                    "requested_output_count": 1,
                    "idempotency_key": idem,
                    "request_fingerprint": fp,
                    "request_status": "created",
                    "provider_request_id": None,
                    "is_simulated": bool(payload.get("p_is_simulated", False)),
                    "created_at": now,
                    "updated_at": now,
                }
                wf_row = {
                    "generation_request_id": gen_id,
                    "background_job_id": job_id,
                    "user_id": uid,
                    "current_stage": "awaiting_worker",
                    "progress_type": "application_stage_estimate",
                    "stage_started_at": None,
                    "stage_completed_at": None,
                    "stage_history": [],
                    "design_availability": "pending",
                    "available_design_ids": [],
                    "outcome_uncertain": False,
                    "normalized_error_code": None,
                    "user_safe_error_message": None,
                    "compatible_room_analysis_id": None,
                    "consent_policy_version": payload.get("p_consent_policy_version"),
                    "created_at": now,
                    "updated_at": now,
                }
                self.background_jobs[job_id] = job_row
                self.design_generation_requests[gen_id] = req_row
                self.design_generation_workflows[gen_id] = wf_row
                return httpx.Response(
                    200,
                    json={
                        "outcome": "created",
                        "request": req_row,
                        "job": _serialize_job_row(job_row),
                        "workflow": wf_row,
                    },
                )

            if rpc_name == "mark_background_job_dispatched":
                job = self.background_jobs.get(str(payload["p_job_id"]))
                if job:
                    job["enqueue_state"] = "enqueued"
                    job["updated_at"] = now
                return httpx.Response(200, json={"outcome": "ok"})

            if rpc_name == "mark_background_job_dispatch_failed":
                job = self.background_jobs.get(str(payload["p_job_id"]))
                if job:
                    job["enqueue_state"] = "dispatch_failed"
                    job["error_code"] = payload.get("p_error_code")
                    job["updated_at"] = now
                return httpx.Response(200, json={"outcome": "ok"})

            if rpc_name == "request_cancel_background_job":
                job = self.background_jobs.get(str(payload["p_job_id"]))
                if not job or job["user_id"] != str(payload["p_user_id"]):
                    return httpx.Response(200, json={"outcome": "not_found", "job": None})
                if job["status"] == "cancelled":
                    return httpx.Response(200, json={"outcome": "already_cancelled", "job": _serialize_job_row(job)})
                if job["status"] in {"succeeded", "failed"}:
                    return httpx.Response(200, json={"outcome": "terminal_conflict", "job": _serialize_job_row(job)})
                job["cancel_requested"] = True
                job["cancel_requested_at"] = now
                if job["status"] in {"queued", "retrying"}:
                    job["status"] = "cancelled"
                    job["completed_at"] = now
                    job["updated_at"] = now
                    wf = next(
                        (w for w in self.design_generation_workflows.values() if w["background_job_id"] == job["id"]),
                        None,
                    )
                    if wf:
                        wf["current_stage"] = "completed"
                        wf["design_availability"] = "unavailable"
                        wf["normalized_error_code"] = "GENERATION_CANCELLED"
                        wf["user_safe_error_message"] = "Design generation was cancelled."
                    return httpx.Response(200, json={"outcome": "cancelled", "job": _serialize_job_row(job)})
                job["updated_at"] = now
                return httpx.Response(200, json={"outcome": "cancel_requested", "job": _serialize_job_row(job)})

            if rpc_name == "claim_background_job_attempt":
                job = self.background_jobs.get(str(payload["p_job_id"]))
                if not job:
                    return httpx.Response(200, json={"outcome": "not_found"})
                if job["status"] in {"succeeded", "failed", "cancelled"}:
                    return httpx.Response(200, json={"outcome": "terminal"})
                if job["status"] == "running":
                    exp = job.get("lease_expires_at")
                    if exp and datetime.fromisoformat(exp) > datetime.now(UTC):
                        return httpx.Response(200, json={"outcome": "already_running"})
                lease = str(uuid.uuid4())
                secs = int(payload.get("p_lease_seconds", 360))
                job["status"] = "running"
                job["attempt_count"] = int(job["attempt_count"]) + 1
                job["lease_token"] = lease
                job["lease_expires_at"] = (datetime.now(UTC) + timedelta(seconds=secs)).isoformat()
                job["started_at"] = job["started_at"] or now
                job["updated_at"] = now
                return httpx.Response(
                    200,
                    json={
                        "outcome": "claimed",
                        "lease_token": lease,
                        "job": _serialize_job_row(job),
                        "payload": job["payload"],
                    },
                )

            if rpc_name == "advance_generation_workflow_stage":
                job = self.background_jobs.get(str(payload["p_job_id"]))
                if not job or job["status"] != "running" or job.get("lease_token") != str(payload["p_lease_token"]):
                    return httpx.Response(200, json={"outcome": "stale_lease", "cancel_requested": False})
                wf = self.design_generation_workflows.get(str(payload["p_generation_id"]))
                if not wf:
                    return httpx.Response(200, json={"outcome": "not_found", "cancel_requested": job["cancel_requested"]})
                prog = payload.get("p_progress")
                if prog is not None:
                    cur = job["progress"]
                    if cur is None or int(prog) > int(cur):
                        job["progress"] = min(max(int(prog), 0), 99)
                secs = int(payload.get("p_extend_lease_seconds") or 360)
                job["lease_expires_at"] = (datetime.now(UTC) + timedelta(seconds=secs)).isoformat()
                job["updated_at"] = now
                wf["current_stage"] = payload["p_stage"]
                wf["stage_started_at"] = now
                wf["stage_history"].append({"stage": payload["p_stage"], "started_at": now})
                if payload.get("p_compatible_analysis_id"):
                    wf["compatible_room_analysis_id"] = payload["p_compatible_analysis_id"]
                wf["updated_at"] = now
                return httpx.Response(
                    200,
                    json={"outcome": "updated", "cancel_requested": bool(job["cancel_requested"]), "workflow": wf},
                )

            if rpc_name == "finalize_generation_workflow":
                job = self.background_jobs.get(str(payload["p_job_id"]))
                if not job or job["status"] != "running" or job.get("lease_token") != str(payload["p_lease_token"]):
                    return httpx.Response(200, json={"outcome": "stale_lease"})
                wf = self.design_generation_workflows.get(str(payload["p_generation_id"]))
                if not wf:
                    return httpx.Response(200, json={"outcome": "not_found"})
                wf["current_stage"] = payload["p_current_stage"]
                wf["stage_completed_at"] = now
                wf["design_availability"] = payload["p_design_availability"]
                wf["available_design_ids"] = list(payload.get("p_available_design_ids") or [])
                wf["outcome_uncertain"] = bool(payload.get("p_outcome_uncertain", False))
                wf["normalized_error_code"] = payload.get("p_normalized_error_code")
                wf["user_safe_error_message"] = payload.get("p_user_safe_error_message")
                wf["updated_at"] = now
                return httpx.Response(200, json={"outcome": "finalized", "workflow": wf})

            if rpc_name == "complete_background_job_attempt":
                job = self.background_jobs.get(str(payload["p_job_id"]))
                if not job or job["status"] != "running" or job.get("lease_token") != str(payload["p_lease_token"]):
                    return httpx.Response(200, json={"outcome": "stale_lease"})
                job["status"] = "succeeded"
                job["progress"] = 100
                job["result_summary"] = payload.get("p_result_summary")
                job["lease_token"] = None
                job["lease_expires_at"] = None
                job["completed_at"] = now
                job["updated_at"] = now
                return httpx.Response(200, json={"outcome": "succeeded"})

            if rpc_name == "acknowledge_background_job_cancelled":
                job = self.background_jobs.get(str(payload["p_job_id"]))
                if not job or job["status"] != "running" or job.get("lease_token") != str(payload["p_lease_token"]):
                    return httpx.Response(200, json={"outcome": "stale_lease"})
                job["status"] = "cancelled"
                job["lease_token"] = None
                job["lease_expires_at"] = None
                job["completed_at"] = now
                job["updated_at"] = now
                wf = next(
                    (w for w in self.design_generation_workflows.values() if w["background_job_id"] == job["id"]),
                    None,
                )
                if wf:
                    wf["current_stage"] = "completed"
                    wf["design_availability"] = "unavailable"
                    wf["normalized_error_code"] = "GENERATION_CANCELLED"
                    wf["user_safe_error_message"] = "Design generation was cancelled."
                return httpx.Response(200, json={"outcome": "cancelled"})

            if rpc_name == "fail_or_retry_background_job":
                job = self.background_jobs.get(str(payload["p_job_id"]))
                if not job or job["status"] != "running" or job.get("lease_token") != str(payload["p_lease_token"]):
                    return httpx.Response(200, json={"outcome": "stale_lease", "job": None})
                job["status"] = "failed"
                job["error_code"] = payload.get("p_error_code")
                job["lease_token"] = None
                job["lease_expires_at"] = None
                job["completed_at"] = now
                job["updated_at"] = now
                return httpx.Response(200, json={"outcome": "failed", "job": _serialize_job_row(job)})

            if rpc_name == "reserve_ai_provider_operation":
                gen_id = str(payload["p_generation_request_id"])
                op_type = str(payload["p_operation_type"])
                existing = next(
                    (
                        o
                        for o in self.ai_provider_operations.values()
                        if o["generation_request_id"] == gen_id
                        and o["operation_type"] == op_type
                        and o["submission_state"] in {"reserved", "submitted", "succeeded", "outcome_uncertain"}
                    ),
                    None,
                )
                if existing is not None:
                    return httpx.Response(200, json={"outcome": "duplicate_blocked", "operation": existing})

                max_cost = Decimal(str(payload["p_authorized_max_cost_usd"]))
                if bool(payload.get("p_enforce_ceiling", True)):
                    ceiling = self._find_ceiling(str(payload["p_user_id"]))
                    if not self._ceiling_allows(ceiling, add_cost=max_cost):
                        return httpx.Response(200, json={"outcome": "budget_exceeded", "operation": None})
                    assert ceiling is not None
                    ceiling["used_operations"] = int(ceiling["used_operations"]) + 1
                    ceiling["reserved_cost_usd"] = str(Decimal(str(ceiling["reserved_cost_usd"])) + max_cost)
                oid = str(uuid.uuid4())
                row = {
                    "id": oid,
                    "operation_id": str(payload["p_operation_id"]),
                    "attempt_number": int(payload["p_attempt_number"]),
                    "generation_request_id": gen_id,
                    "user_id": str(payload["p_user_id"]),
                    "operation_type": op_type,
                    "provider": payload["p_provider"],
                    "model": payload["p_model"],
                    "submission_state": "reserved",
                    "provider_request_id": None,
                    "authorized_max_cost_usd": str(max_cost),
                    "estimated_cost_usd": None,
                    "actual_cost_usd": None,
                    "outcome_certainty": "certain",
                    "error_code": None,
                    "is_simulated": bool(payload.get("p_is_simulated", False)),
                    "submitted_at": None,
                    "completed_at": None,
                    "created_at": now,
                    "updated_at": now,
                }
                self.ai_provider_operations[oid] = row
                return httpx.Response(200, json={"outcome": "reserved", "operation": row})

            if rpc_name == "mark_ai_provider_operation_submitted":
                op = next(
                    (
                        o
                        for o in self.ai_provider_operations.values()
                        if o["operation_id"] == str(payload["p_operation_id"])
                        and int(o["attempt_number"]) == int(payload["p_attempt_number"])
                        and o["submission_state"] == "reserved"
                    ),
                    None,
                )
                if not op:
                    return httpx.Response(200, json={"outcome": "not_found", "operation": None})
                op["submission_state"] = "submitted"
                op["submitted_at"] = now
                op["updated_at"] = now
                return httpx.Response(200, json={"outcome": "submitted", "operation": op})

            if rpc_name == "finalize_ai_provider_operation":
                op = next(
                    (
                        o
                        for o in self.ai_provider_operations.values()
                        if o["operation_id"] == str(payload["p_operation_id"])
                        and int(o["attempt_number"]) == int(payload["p_attempt_number"])
                    ),
                    None,
                )
                if not op:
                    return httpx.Response(200, json={"outcome": "not_found"})
                state = str(payload["p_submission_state"])
                op["submission_state"] = state
                op["provider_request_id"] = payload.get("p_provider_request_id") or op["provider_request_id"]
                if payload.get("p_estimated_cost_usd") is not None:
                    op["estimated_cost_usd"] = str(payload["p_estimated_cost_usd"])
                if payload.get("p_actual_cost_usd") is not None:
                    op["actual_cost_usd"] = str(payload["p_actual_cost_usd"])
                op["outcome_certainty"] = "uncertain" if state == "outcome_uncertain" else "certain"
                op["error_code"] = payload.get("p_error_code")
                op["completed_at"] = now
                op["updated_at"] = now

                if state != "outcome_uncertain" and not op["is_simulated"]:
                    ceiling = self._find_ceiling(op["user_id"])
                    if ceiling is not None:
                        auth_max = Decimal(str(op["authorized_max_cost_usd"]))
                        if state in {"cancelled_before_submit", "failed_definitive"} and payload.get("p_release_ceiling_on_cancel_or_fail"):
                            ceiling["used_operations"] = max(int(ceiling["used_operations"]) - 1, 0)
                            ceiling["reserved_cost_usd"] = str(max(Decimal(str(ceiling["reserved_cost_usd"])) - auth_max, Decimal("0")))
                        elif state == "succeeded":
                            final_cost = Decimal(str(payload.get("p_actual_cost_usd") or payload.get("p_estimated_cost_usd") or auth_max))
                            ceiling["reserved_cost_usd"] = str(max(Decimal(str(ceiling["reserved_cost_usd"])) - auth_max, Decimal("0")))
                            ceiling["spent_cost_usd"] = str(Decimal(str(ceiling["spent_cost_usd"])) + max(final_cost, Decimal("0")))
                return httpx.Response(200, json={"outcome": "finalized", "operation": op})

            if rpc_name == "find_undispatched_generation_jobs":
                older = int(payload.get("p_older_than_seconds", 30))
                limit = int(payload.get("p_limit", 50))
                cutoff = datetime.now(UTC) - timedelta(seconds=older)
                jobs = [
                    {
                        "job_id": j["id"],
                        "user_id": j["user_id"],
                        "project_id": j["project_id"],
                        "room_id": j["room_id"],
                        "enqueue_state": j["enqueue_state"],
                        "created_at": j["created_at"],
                    }
                    for j in self.background_jobs.values()
                    if j["job_type"] == "generate_room_design"
                    and j["status"] == "queued"
                    and int(j["attempt_count"]) == 0
                    and j["enqueue_state"] in {"pending_enqueue", "dispatch_failed"}
                    and datetime.fromisoformat(j["created_at"]) <= cutoff
                ][:limit]
                return httpx.Response(200, json={"jobs": jobs})

        return httpx.Response(404, json={"message": f"Unknown RPC {rpc_name}"})
