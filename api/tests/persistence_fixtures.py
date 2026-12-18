"""Stateful PostgREST, RPC, and private Storage mock backend for PART 12.7 tests."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
import json
import re
from typing import Any
from urllib.parse import parse_qs
import uuid

import httpx

from app.schemas.design_persistence import contains_forbidden_persistence_content
from tests.storage_fixtures import MockRoomStorageSupabaseBackend, make_synthetic_image_bytes


_PRIVILEGED_PERSISTENCE_RPCS = frozenset(
    {
        "record_room_image_version_and_set_current",
        "record_room_analysis",
        "create_design_generation_request",
        "transition_generation_request_status",
        "reserve_generated_design_record",
        "finalize_generated_design_storage",
        "record_geometry_evaluation",
        "begin_generated_design_deletion",
        "complete_generated_design_deletion",
        "set_generated_design_saved",
        "record_ai_usage",
        "find_designs_requiring_reconciliation",
    }
)

_PERSISTENCE_TABLES = frozenset(
    {
        "room_image_versions",
        "room_analyses",
        "design_generation_requests",
        "generated_designs",
        "geometry_evaluations",
        "ai_usage_records",
    }
)

_DESIGN_PATH_RE = re.compile(
    r"^([0-9a-f-]{36})/([0-9a-f-]{36})/([0-9a-f-]{36})/([0-9a-f-]{36})/([0-9a-f-]{36})\.(jpg|jpeg|png|webp)$",
    re.IGNORECASE,
)


class MockAIPersistenceSupabaseBackend(MockRoomStorageSupabaseBackend):
    """Simulates all 6 persistence tables, RPC invariants, RLS, and `generated-designs` Storage."""

    def __init__(self, keypair: Any) -> None:
        super().__init__(keypair)
        self.room_image_versions: dict[str, dict[str, Any]] = {}
        self.room_analyses: dict[str, dict[str, Any]] = {}
        self.design_generation_requests: dict[str, dict[str, Any]] = {}
        self.generated_designs: dict[str, dict[str, Any]] = {}
        self.geometry_evaluations: dict[str, dict[str, Any]] = {}
        self.ai_usage_records: dict[str, dict[str, Any]] = {}
        self.generated_design_objects: dict[str, dict[str, Any]] = {}
        self.generated_storage_max_bytes = 20 * 1024 * 1024

        # Failure-injection flags for DB/Storage consistency & recovery testing
        self.force_design_upload_fail = False
        self.force_design_finalize_fail = False
        self.force_design_remove_fail = False
        self.force_generated_sign_fail = False
        self.pre_design_finalize_hook: Any = None

    def _utcnow(self) -> str:
        return datetime.now(UTC).isoformat()

    async def handle_request(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path

        # Private generated-designs bucket interception (Storage API)
        if "/generated-designs" in path and path.startswith("/storage/v1/object/"):
            return await self._handle_generated_storage_request(request, path)

        # Trusted persistence RPCs
        if path.startswith("/rest/v1/rpc/"):
            rpc_name = path.rsplit("/", 1)[-1]
            if rpc_name in _PRIVILEGED_PERSISTENCE_RPCS:
                if not self._is_admin_secret_request(request):
                    return httpx.Response(
                        403,
                        json={
                            "code": "42501",
                            "message": f"permission denied for function {rpc_name}",
                        },
                    )
                payload = json.loads(request.content.decode("utf-8")) if request.content else {}
                return await self._dispatch_persistence_rpc(rpc_name, payload)

        # Persistence table PostgREST queries
        for table_name in _PERSISTENCE_TABLES:
            if path.endswith(f"/rest/v1/{table_name}"):
                return await self._handle_persistence_table_request(request, table_name)

        return await super().handle_request(request)

    async def _handle_persistence_table_request(
        self,
        request: httpx.Request,
        table_name: str,
    ) -> httpx.Response:
        method = request.method.upper()
        if not self._is_admin_secret_request(request):
            user_id = self._caller_uid(request)
            if not user_id:
                return httpx.Response(
                    401,
                    json={"code": "PGRST301", "message": "Authentication required."},
                )
            if method != "GET":
                return httpx.Response(
                    403,
                    json={
                        "code": "42501",
                        "message": f"permission denied for table {table_name}",
                    },
                )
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
                    expected: Any = target == "true"
                    rows = [r for r in rows if r.get(key) is expected]
                else:
                    rows = [r for r in rows if str(r.get(key)) == target]
            elif val == "is.null":
                rows = [r for r in rows if r.get(key) is None]
            elif val.startswith("in.(") and val.endswith(")"):
                allowed = {v.strip() for v in val[4:-1].split(",") if v.strip()}
                rows = [r for r in rows if str(r.get(key)) in allowed]

        if "order" in qs:
            order_spec = qs["order"][0]
            field, _, direction = order_spec.partition(".")
            rows.sort(
                key=lambda r: str(r.get(field) or ""),
                reverse=(direction == "desc"),
            )
        if "limit" in qs:
            rows = rows[: int(qs["limit"][0])]

        return httpx.Response(200, json=rows)

    async def _handle_generated_storage_request(
        self,
        request: httpx.Request,
        path: str,
    ) -> httpx.Response:
        is_admin = self._is_admin_secret_request(request)
        user_id = None if is_admin else self._caller_uid(request)
        method = request.method.upper()

        if path.startswith("/storage/v1/object/sign/generated-designs/"):
            object_path = path.split("/storage/v1/object/sign/generated-designs/", 1)[1]
            if not is_admin:
                # Simulate Storage RLS SELECT gate for authenticated callers
                if not user_id:
                    return httpx.Response(401, json={"error": "Unauthorized"})
                design = next(
                    (
                        d
                        for d in self.generated_designs.values()
                        if d["storage_path"] == object_path
                        and d["user_id"] == user_id
                        and d["publication_status"] in {"available", "private_review"}
                        and d["deleted_at"] is None
                        and d["storage_verified_at"] is not None
                    ),
                    None,
                )
                if design is None:
                    return httpx.Response(404, json={"error": "Object not found", "statusCode": "404"})
            if self.force_generated_sign_fail:
                return httpx.Response(500, json={"error": "Storage sign error"})
            if object_path not in self.generated_design_objects:
                return httpx.Response(
                    404,
                    json={"statusCode": "404", "error": "not_found", "message": "Object not found"},
                )
            body = json.loads(request.content.decode("utf-8")) if request.content else {}
            expires = str(body.get("expiresIn", "300"))
            signed_rel = f"/object/sign/generated-designs/{object_path}?token=mock_{expires}_{uuid.uuid4().hex}"
            return httpx.Response(200, json={"signedURL": signed_rel})

        if path == "/storage/v1/object/generated-designs" and method == "DELETE":
            if not is_admin:
                return httpx.Response(403, json={"code": "42501", "error": "Direct delete denied"})
            if self.force_design_remove_fail:
                return httpx.Response(500, json={"error": "Simulated storage remove error"})
            body = json.loads(request.content.decode("utf-8")) if request.content else {}
            prefixes = body.get("prefixes") or []
            for p in prefixes:
                self.generated_design_objects.pop(p, None)
            return httpx.Response(200, json=[{"name": p} for p in prefixes])

        if path.startswith("/storage/v1/object/generated-designs/"):
            object_path = path.split("/storage/v1/object/generated-designs/", 1)[1]
            if method in {"POST", "PUT"}:
                if not is_admin:
                    return httpx.Response(403, json={"code": "42501", "error": "Direct upload denied"})
                if self.force_design_upload_fail:
                    return httpx.Response(500, json={"error": "Simulated upload failure"})
                if ".." in object_path or not _DESIGN_PATH_RE.fullmatch(object_path):
                    return httpx.Response(400, json={"error": "Invalid canonical path"})
                if len(request.content) > self.generated_storage_max_bytes:
                    return httpx.Response(413, json={"error": "Payload too large"})
                if object_path in self.generated_design_objects and request.headers.get("x-upsert") != "true":
                    return httpx.Response(409, json={"error": "Already exists"})
                self.generated_design_objects[object_path] = {
                    "bytes": request.content,
                    "content_type": request.headers.get("content-type", "image/jpeg"),
                }
                return httpx.Response(200, json={"Key": f"generated-designs/{object_path}"})

        return httpx.Response(404, json={"error": "Not found"})

    async def _dispatch_persistence_rpc(
        self,
        rpc_name: str,
        payload: dict[str, Any],
    ) -> httpx.Response:
        if rpc_name == "record_room_image_version_and_set_current":
            uid = payload.get("p_user_id")
            pid = payload.get("p_project_id")
            rid = payload.get("p_room_id")
            new_path = payload.get("p_new_path")
            expected_old = payload.get("p_expected_old_path")
            project = self.projects.get(str(pid))
            if not project or project["user_id"] != uid:
                return httpx.Response(200, json={"outcome": "not_found"})
            if project["status"] == "archived":
                return httpx.Response(200, json={"outcome": "project_archived"})
            room = self.rooms.get(str(rid))
            if not room or room["project_id"] != pid:
                return httpx.Response(200, json={"outcome": "not_found"})
            if room.get("original_image_path") != expected_old:
                return httpx.Response(
                    200,
                    json={"outcome": "conflict", "previous_path": room.get("original_image_path")},
                )
            now = self._utcnow()
            max_ver = 0
            for v in self.room_image_versions.values():
                if v["room_id"] == rid:
                    max_ver = max(max_ver, int(v["version_number"]))
                    if v["is_current"] and v["deleted_at"] is None:
                        v["is_current"] = False
                        v["superseded_at"] = now
                        v["updated_at"] = now
            vid = str(uuid.uuid4())
            ver_num = max_ver + 1
            self.room_image_versions[vid] = {
                "id": vid,
                "room_id": rid,
                "project_id": pid,
                "user_id": uid,
                "version_number": ver_num,
                "storage_path": new_path,
                "content_type": payload.get("p_content_type", "image/jpeg"),
                "width": payload.get("p_width"),
                "height": payload.get("p_height"),
                "size_bytes": payload.get("p_size_bytes"),
                "content_sha256": payload.get("p_content_sha256"),
                "is_legacy_backfill": bool(payload.get("p_is_legacy_backfill", False)),
                "is_current": True,
                "superseded_at": None,
                "deleted_at": None,
                "created_at": now,
                "updated_at": now,
            }
            prev_path = room.get("original_image_path")
            room["original_image_path"] = new_path
            room["current_image_version_id"] = vid
            room["updated_at"] = now
            return httpx.Response(
                200,
                json={
                    "outcome": "updated",
                    "previous_path": prev_path,
                    "version_id": vid,
                    "version_number": ver_num,
                    "updated_at": now,
                },
            )

        if rpc_name == "record_room_analysis":
            uid = payload["p_user_id"]
            rid = payload["p_room_id"]
            vid = payload["p_room_image_version_id"]
            analysis_data = payload["p_analysis_data"]
            if contains_forbidden_persistence_content(analysis_data):
                return httpx.Response(400, json={"code": "23514", "message": "Forbidden JSON content"})
            riv = self.room_image_versions.get(str(vid))
            if not riv or riv["room_id"] != rid or riv["user_id"] != uid:
                return httpx.Response(200, json={"outcome": "not_found", "analysis": None})
            proj = self.projects.get(riv["project_id"])
            if proj and proj["status"] == "archived":
                return httpx.Response(200, json={"outcome": "project_archived", "analysis": None})
            if riv["deleted_at"] is not None:
                return httpx.Response(200, json={"outcome": "version_deleted", "analysis": None})
            aid = str(uuid.uuid4())
            row = {
                "id": aid,
                "room_image_version_id": vid,
                "room_id": rid,
                "user_id": uid,
                "provider": payload["p_provider"],
                "model": payload["p_model"],
                "schema_version": payload["p_schema_version"],
                "instruction_version": payload["p_instruction_version"],
                "provider_request_id": payload.get("p_provider_request_id"),
                "analysis_data": analysis_data,
                "image_suitability": payload["p_image_suitability"],
                "analysis_status": payload["p_analysis_status"],
                "failure_code": payload.get("p_failure_code"),
                "processing_duration_ms": payload.get("p_processing_duration_ms", 0),
                "is_simulated": bool(payload.get("p_is_simulated", False)),
                "created_at": self._utcnow(),
            }
            self.room_analyses[aid] = row
            return httpx.Response(200, json={"outcome": "recorded", "analysis": row})

        if rpc_name == "create_design_generation_request":
            uid = payload["p_user_id"]
            pid = payload["p_project_id"]
            rid = payload["p_room_id"]
            vid = payload["p_room_image_version_id"]
            raid = payload.get("p_room_analysis_id")
            idem = payload.get("p_idempotency_key")
            fp = payload["p_request_fingerprint"]
            pref = payload["p_preference_snapshot"]
            plan = payload["p_design_plan_snapshot"]
            if contains_forbidden_persistence_content(pref) or contains_forbidden_persistence_content(plan):
                return httpx.Response(400, json={"code": "23514", "message": "Forbidden JSON content"})
            if idem is not None:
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
                        return httpx.Response(200, json={"outcome": "idempotent_hit", "request": existing})
                    return httpx.Response(200, json={"outcome": "idempotency_conflict", "request": None})
            proj = self.projects.get(str(pid))
            if not proj or proj["user_id"] != uid:
                return httpx.Response(200, json={"outcome": "not_found", "request": None})
            if proj["status"] == "archived":
                return httpx.Response(200, json={"outcome": "project_archived", "request": None})
            riv = self.room_image_versions.get(str(vid))
            if not riv or riv["room_id"] != rid or riv["project_id"] != pid or riv["user_id"] != uid:
                return httpx.Response(200, json={"outcome": "not_found", "request": None})
            if riv["deleted_at"] is not None:
                return httpx.Response(200, json={"outcome": "version_deleted", "request": None})
            if raid is not None:
                ra = self.room_analyses.get(str(raid))
                if not ra or ra["room_image_version_id"] != vid or ra["analysis_status"] != "succeeded":
                    return httpx.Response(400, json={"code": "23503", "message": "Analysis/version mismatch"})
            now = self._utcnow()
            req_id = str(uuid.uuid4())
            row = {
                "id": req_id,
                "user_id": uid,
                "project_id": pid,
                "room_id": rid,
                "room_image_version_id": vid,
                "room_analysis_id": raid,
                "background_job_id": payload.get("p_background_job_id"),
                "interior_style_id": payload.get("p_interior_style_id"),
                "provider": payload["p_provider"],
                "model": payload["p_model"],
                "preference_snapshot": pref,
                "design_plan_snapshot": plan,
                "prompt_template_version": payload["p_prompt_template_version"],
                "style_definition_version": payload["p_style_definition_version"],
                "prompt_package_schema_version": payload["p_prompt_package_schema_version"],
                "generation_policy_version": payload["p_generation_policy_version"],
                "prompt_fingerprint": payload["p_prompt_fingerprint"],
                "requested_output_count": payload["p_requested_output_count"],
                "idempotency_key": idem,
                "request_fingerprint": fp,
                "request_status": "created",
                "provider_request_id": None,
                "is_simulated": bool(payload.get("p_is_simulated", False)),
                "created_at": now,
                "updated_at": now,
            }
            self.design_generation_requests[req_id] = row
            return httpx.Response(200, json={"outcome": "created", "request": row})

        if rpc_name == "transition_generation_request_status":
            req = self.design_generation_requests.get(str(payload["p_request_id"]))
            if not req or req["user_id"] != payload["p_user_id"]:
                return httpx.Response(200, json={"outcome": "not_found", "request": None})
            exp = payload.get("p_expected_status")
            new_status = payload["p_new_status"]
            if exp is not None and req["request_status"] != exp:
                return httpx.Response(200, json={"outcome": "conflict", "request": req})
            if req["request_status"] in {"completed", "failed", "cancelled"} and req["request_status"] != new_status:
                return httpx.Response(200, json={"outcome": "conflict", "request": req})
            req["request_status"] = new_status
            if payload.get("p_provider_request_id"):
                req["provider_request_id"] = payload["p_provider_request_id"]
            req["updated_at"] = self._utcnow()
            return httpx.Response(200, json={"outcome": "updated", "request": req})

        if rpc_name == "reserve_generated_design_record":
            req = self.design_generation_requests.get(str(payload["p_generation_request_id"]))
            if not req or req["user_id"] != payload["p_user_id"]:
                return httpx.Response(200, json={"outcome": "not_found", "design": None})
            idx = int(payload["p_output_index"])
            if idx < 0 or idx >= int(req["requested_output_count"]):
                return httpx.Response(200, json={"outcome": "invalid_output_index", "design": None})
            if any(
                d["generation_request_id"] == req["id"] and d["output_index"] == idx
                for d in self.generated_designs.values()
            ):
                return httpx.Response(200, json={"outcome": "duplicate_output_index", "design": None})
            did = str(payload["p_design_id"])
            now = self._utcnow()
            row = {
                "id": did,
                "generation_request_id": req["id"],
                "user_id": req["user_id"],
                "project_id": req["project_id"],
                "room_id": req["room_id"],
                "room_image_version_id": req["room_image_version_id"],
                "output_index": idx,
                "storage_path": payload["p_storage_path"],
                "content_type": payload["p_content_type"],
                "width": payload["p_width"],
                "height": payload["p_height"],
                "size_bytes": payload["p_size_bytes"],
                "content_sha256": payload["p_content_sha256"],
                "provider_output_id": payload.get("p_provider_output_id"),
                "technical_validation_status": payload.get("p_technical_validation_status", "passed"),
                "geometry_validation_status": "not_evaluated",
                "authoritative_geometry_evaluation_id": None,
                "publication_status": "pending_storage",
                "is_saved": False,
                "is_simulated": bool(payload.get("p_is_simulated", False)),
                "storage_verified_at": None,
                "deleted_at": None,
                "created_at": now,
                "updated_at": now,
            }
            self.generated_designs[did] = row
            return httpx.Response(200, json={"outcome": "reserved", "design": row})

        if rpc_name == "finalize_generated_design_storage":
            if self.pre_design_finalize_hook is not None:
                self.pre_design_finalize_hook()
            if self.force_design_finalize_fail:
                return httpx.Response(500, json={"code": "XX000", "message": "Simulated finalize error"})
            did = str(payload["p_design_id"])
            target = payload["p_target_publication_status"]
            design = self.generated_designs.get(did)
            if not design or design["user_id"] != payload["p_user_id"]:
                return httpx.Response(200, json={"outcome": "not_found", "design": None})
            if design["publication_status"] != "pending_storage" or design["deleted_at"] is not None:
                return httpx.Response(200, json={"outcome": "conflict", "design": design})
            if target == "available" and (
                design["technical_validation_status"] not in {"passed", "passed_with_warnings"}
                or design["geometry_validation_status"] == "rejected"
            ):
                return httpx.Response(200, json={"outcome": "policy_rejected", "design": design})
            now = self._utcnow()
            design["publication_status"] = target
            design["storage_verified_at"] = now
            design["updated_at"] = now
            return httpx.Response(200, json={"outcome": "finalized", "design": design})

        if rpc_name == "record_geometry_evaluation":
            eval_data = payload["p_evaluation_data"]
            if contains_forbidden_persistence_content(eval_data):
                return httpx.Response(400, json={"code": "23514", "message": "Forbidden JSON content"})
            design = self.generated_designs.get(str(payload["p_generated_design_id"]))
            if not design or design["user_id"] != payload["p_user_id"]:
                return httpx.Response(200, json={"outcome": "not_found", "evaluation": None, "design": None})
            if design["deleted_at"] is not None or design["publication_status"] in {"deletion_pending", "deleted"}:
                return httpx.Response(200, json={"outcome": "design_deleted", "evaluation": None, "design": design})
            eid = str(uuid.uuid4())
            now = self._utcnow()
            acc = payload["p_acceptance_status"]
            ev = {
                "id": eid,
                "generated_design_id": design["id"],
                "user_id": payload["p_user_id"],
                "schema_version": payload["p_schema_version"],
                "evaluation_policy_version": payload["p_evaluation_policy_version"],
                "evaluation_method": payload["p_evaluation_method"],
                "acceptance_status": acc,
                "provider": payload.get("p_provider"),
                "model": payload.get("p_model"),
                "provider_request_id": payload.get("p_provider_request_id"),
                "evaluation_data": eval_data,
                "processing_duration_ms": payload.get("p_processing_duration_ms", 0),
                "is_simulated": bool(payload.get("p_is_simulated", False)),
                "created_at": now,
            }
            self.geometry_evaluations[eid] = ev
            design["geometry_validation_status"] = acc
            design["authoritative_geometry_evaluation_id"] = eid
            if acc == "rejected":
                design["publication_status"] = "rejected"
                design["is_saved"] = False
            elif acc == "review_required" and design["publication_status"] == "available":
                design["publication_status"] = "private_review"
            design["updated_at"] = now
            return httpx.Response(200, json={"outcome": "recorded", "evaluation": ev, "design": design})

        if rpc_name == "begin_generated_design_deletion":
            design = self.generated_designs.get(str(payload["p_design_id"]))
            if not design or design["user_id"] != payload["p_user_id"]:
                return httpx.Response(200, json={"outcome": "not_found", "storage_path": None, "design": None})
            proj = self.projects.get(design["project_id"])
            if proj and proj["status"] == "archived":
                return httpx.Response(200, json={"outcome": "project_archived", "storage_path": None, "design": design})
            if design["publication_status"] == "deleted" or design["deleted_at"] is not None:
                return httpx.Response(
                    200,
                    json={"outcome": "already_deleted", "storage_path": design["storage_path"], "design": design},
                )
            design["publication_status"] = "deletion_pending"
            design["is_saved"] = False
            design["updated_at"] = self._utcnow()
            return httpx.Response(
                200,
                json={"outcome": "deletion_pending", "storage_path": design["storage_path"], "design": design},
            )

        if rpc_name == "complete_generated_design_deletion":
            design = self.generated_designs.get(str(payload["p_design_id"]))
            if not design or design["user_id"] != payload["p_user_id"]:
                return httpx.Response(200, json={"outcome": "not_found", "design": None})
            if design["publication_status"] == "deleted" or design["deleted_at"] is not None:
                return httpx.Response(200, json={"outcome": "already_deleted", "design": design})
            if design["publication_status"] not in {"deletion_pending", "pending_storage", "rejected"}:
                return httpx.Response(200, json={"outcome": "conflict", "design": design})
            now = self._utcnow()
            design["publication_status"] = "deleted"
            design["deleted_at"] = now
            design["is_saved"] = False
            design["updated_at"] = now
            return httpx.Response(200, json={"outcome": "deleted", "design": design})

        if rpc_name == "set_generated_design_saved":
            design = self.generated_designs.get(str(payload["p_design_id"]))
            if not design or design["user_id"] != payload["p_user_id"]:
                return httpx.Response(200, json={"outcome": "not_found", "design": None})
            proj = self.projects.get(design["project_id"])
            if proj and proj["status"] == "archived":
                return httpx.Response(200, json={"outcome": "project_archived", "design": design})
            if design["publication_status"] not in {"available", "private_review"} or design["deleted_at"] is not None:
                return httpx.Response(200, json={"outcome": "conflict", "design": design})
            design["is_saved"] = bool(payload["p_is_saved"])
            design["updated_at"] = self._utcnow()
            return httpx.Response(200, json={"outcome": "updated", "design": design})

        if rpc_name == "record_ai_usage":
            usage_data = payload.get("p_usage_data") or {}
            if contains_forbidden_persistence_content(usage_data):
                return httpx.Response(400, json={"code": "23514", "message": "Forbidden JSON content"})
            op_id = str(payload["p_operation_id"])
            att = int(payload["p_attempt_number"])
            existing = next(
                (
                    u
                    for u in self.ai_usage_records.values()
                    if u["operation_id"] == op_id and u["attempt_number"] == att
                ),
                None,
            )
            if existing is not None:
                return httpx.Response(200, json={"outcome": "duplicate_ignored", "usage_record": existing})
            uid = str(uuid.uuid4())
            row = {
                "id": uid,
                "user_id": payload["p_user_id"],
                "generation_request_id": payload.get("p_generation_request_id"),
                "room_analysis_id": payload.get("p_room_analysis_id"),
                "geometry_evaluation_id": payload.get("p_geometry_evaluation_id"),
                "operation_id": op_id,
                "attempt_number": att,
                "operation_type": payload["p_operation_type"],
                "provider": payload["p_provider"],
                "model": payload["p_model"],
                "provider_request_id": payload.get("p_provider_request_id"),
                "operation_status": payload["p_operation_status"],
                "usage_data": usage_data,
                "estimated_cost": payload.get("p_estimated_cost"),
                "actual_cost": payload.get("p_actual_cost"),
                "billing_currency": payload.get("p_billing_currency", "USD"),
                "pricing_reference_version": payload.get("p_pricing_reference_version"),
                "processing_duration_ms": payload.get("p_processing_duration_ms", 0),
                "is_simulated": bool(payload.get("p_is_simulated", False)),
                "created_at": self._utcnow(),
            }
            self.ai_usage_records[uid] = row
            return httpx.Response(200, json={"outcome": "recorded", "usage_record": row})

        if rpc_name == "find_designs_requiring_reconciliation":
            older = int(payload.get("p_older_than_seconds", 900))
            limit = int(payload.get("p_limit", 50))
            cutoff = datetime.now(UTC) - timedelta(seconds=older)
            pending = [
                d
                for d in self.generated_designs.values()
                if d["publication_status"] == "pending_storage"
                and d["deleted_at"] is None
                and datetime.fromisoformat(d["created_at"]) <= cutoff
            ][:limit]
            deleting = [
                d
                for d in self.generated_designs.values()
                if d["publication_status"] == "deletion_pending"
                and d["deleted_at"] is None
                and datetime.fromisoformat(d["updated_at"]) <= cutoff
            ][:limit]
            return httpx.Response(
                200,
                json={
                    "cutoff_utc": cutoff.isoformat(),
                    "pending_storage_designs": pending,
                    "deletion_pending_designs": deleting,
                },
            )

        return httpx.Response(404, json={"message": f"Unknown RPC {rpc_name}"})
