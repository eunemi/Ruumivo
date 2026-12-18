"""API contract, preflight, security, idempotency, cancel & design retrieval tests (PART 12.8)."""

from __future__ import annotations

import asyncio
import hashlib
import json
from typing import Any
import unittest
from uuid import UUID, uuid4

import httpx

from app.core.config import get_settings
from app.core.errors import QueueServiceUnavailableError
from app.core.security import SupabaseJwtVerifier
from app.main import create_application
from tests.ai.generation_fixtures import make_textured_room_bytes
from tests.asgi_helpers import invoke_asgi
from tests.jwt_fixtures import (
    TEST_PUBLISHABLE_KEY,
    TEST_SUPABASE_URL,
    USER_A_ID,
    USER_B_ID,
    EphemeralEcKeypair,
)
from tests.room_fixtures import (
    DEFAULT_ACTIVE_STYLE_ALT_ID,
    DEFAULT_ACTIVE_STYLE_ID,
    DEFAULT_INACTIVE_STYLE_ID,
)
from tests.storage_fixtures import TEST_SECRET_KEY
from tests.workflow_fixtures import _WORKFLOW_RPCS, _WORKFLOW_TABLES, MockWorkflowSupabaseBackend


class _StubDispatcher:
    """In-memory dispatcher recording enqueued job IDs or simulating Redis failure."""

    def __init__(self, *, fail_enqueue: bool = False) -> None:
        self.enqueued: list[UUID] = []
        self.cancelled: list[UUID] = []
        self.fail_enqueue = fail_enqueue

    def enqueue_job(self, *, job_id: UUID, max_retries: int) -> str:
        assert max_retries == 0
        if self.fail_enqueue:
            raise QueueServiceUnavailableError()
        self.enqueued.append(job_id)
        return f"testing-ruumivo-default__{job_id}"

    def cancel_queued_job(self, *, job_id: UUID) -> bool:
        self.cancelled.append(job_id)
        return True


async def _call_json(
    app: Any,
    method: str,
    path: str,
    *,
    headers: dict[str, str] | None = None,
    query_string: str = "",
    json_body: dict[str, object] | None = None,
) -> tuple[int, dict[str, str], dict[str, Any]]:
    hdr_list: list[tuple[str, str]] = list((headers or {}).items())
    raw_body = b""
    if json_body is not None:
        raw_body = json.dumps(json_body).encode("utf-8")
        hdr_list.append(("Content-Type", "application/json"))
    status_code, resp_headers, resp_bytes = await invoke_asgi(
        app,
        method,
        path,
        headers=hdr_list,
        query_string=query_string,
        body=raw_body,
    )
    parsed = json.loads(resp_bytes.decode("utf-8")) if resp_bytes else {}
    return status_code, resp_headers, parsed


class AIGenerationApiTests(unittest.TestCase):
    """Covers all 7 HTTP endpoints, authorization boundaries, preflight rules, and error envelopes."""

    def _build_app(
        self,
        *,
        backend: MockWorkflowSupabaseBackend,
        dispatcher: _StubDispatcher | None = None,
        workflow_enabled: bool = True,
        emergency_disable: bool = False,
        ai_enabled: bool = True,
        ai_generation_enabled: bool = True,
        allow_simulated: bool = False,
        image_provider: str = "google_imagen",
        image_model: str = "imagen-3",
        max_concurrent: int = 2,
    ) -> tuple[Any, httpx.AsyncClient]:
        settings = get_settings(
            env_file=None,
            app_env="testing",
            supabase_url=TEST_SUPABASE_URL,
            supabase_publishable_key=TEST_PUBLISHABLE_KEY,
            supabase_secret_key=TEST_SECRET_KEY,
            ai_enabled=ai_enabled,
            ai_generation_enabled=ai_generation_enabled,
            ai_workflow_enabled=workflow_enabled,
            ai_generation_emergency_disable=emergency_disable,
            ai_image_provider=image_provider,
            ai_image_model=image_model,
            ai_image_api_key="test-key-never-called" if image_provider != "deterministic_test" else None,
            ai_test_adapters_enabled=allow_simulated,
            ai_allow_simulated_workflows=allow_simulated,
            ai_generation_max_concurrent_per_user=max_concurrent,
            ai_consent_policy_version="dpdp-v1",
        )
        app = create_application(settings)
        http_client = httpx.AsyncClient(transport=httpx.MockTransport(backend.handle_request))
        app.state.supabase_http_client = http_client
        app.state.jwt_verifier = SupabaseJwtVerifier(settings, http_client=http_client)
        app.state.job_dispatcher = dispatcher
        return app, http_client

    def _seed_room_with_version(
        self,
        backend: MockWorkflowSupabaseBackend,
        *,
        user_id: str = USER_A_ID,
        status: str = "active",
        with_image: bool = True,
        style_id: str | None = DEFAULT_ACTIVE_STYLE_ID,
    ) -> tuple[str, str]:
        project = backend.seed_project(user_id=user_id, title="Living Makeover", status=status)
        room = backend.seed_room(
            project_id=project["id"],
            name="Living Room",
            room_type="living_room",
            preferred_style_id=style_id,
            budget_min="50000.00",
            budget_max="150000.00",
            currency="INR",
            design_notes="Keep morning sunlight clear.",
        )
        if with_image:
            img_bytes = make_textured_room_bytes(400, 300, fmt="JPEG")
            obj_path = f"{user_id}/{project['id']}/{room['id']}/{uuid4()}.jpg"
            ver_id = str(uuid4())
            now = backend._utcnow()
            backend.storage_objects[obj_path] = {"bytes": img_bytes, "content_type": "image/jpeg"}
            backend.rooms[room["id"]]["original_image_path"] = obj_path
            backend.rooms[room["id"]]["current_image_version_id"] = ver_id
            backend.room_image_versions[ver_id] = {
                "id": ver_id,
                "room_id": room["id"],
                "project_id": project["id"],
                "user_id": user_id,
                "version_number": 1,
                "storage_path": obj_path,
                "content_type": "image/jpeg",
                "width": 400,
                "height": 300,
                "size_bytes": len(img_bytes),
                "content_sha256": hashlib.sha256(img_bytes).hexdigest(),
                "is_legacy_backfill": False,
                "is_current": True,
                "superseded_at": None,
                "deleted_at": None,
                "created_at": now,
                "updated_at": now,
            }
        return project["id"], room["id"]

    def _valid_body(self, **overrides: object) -> dict[str, object]:
        body: dict[str, object] = {
            "consent_confirmed": True,
            "consent_policy_version": "dpdp-v1",
            "redesign_intensity": "balanced_makeover",
            "items_to_preserve": ["teak sofa"],
        }
        body.update(overrides)
        return body

    def test_preflight_blocks_unauthenticated_disabled_missing_consent_and_bad_inputs(self) -> None:
        keypair = EphemeralEcKeypair("api-gen-kid")
        token_a = keypair.issue_token(sub=USER_A_ID)
        backend = MockWorkflowSupabaseBackend(keypair)
        pid, rid = self._seed_room_with_version(backend)
        backend.seed_spending_ceiling(user_id=USER_A_ID)
        base_url = f"/api/v1/projects/{pid}/rooms/{rid}/generations"

        async def _run() -> None:
            # 1. Disabled emergency kill-switch -> 503 AI_DISABLED
            app_dis, hc_dis = self._build_app(backend=backend, dispatcher=_StubDispatcher(), emergency_disable=True)
            try:
                sc, hdrs, data = await _call_json(
                    app_dis,
                    "POST",
                    base_url,
                    headers={"Authorization": f"Bearer {token_a}", "Idempotency-Key": "idem-dis-01"},
                    json_body=self._valid_body(),
                )
                self.assertEqual(sc, 503)
                self.assertEqual(data["error"]["code"], "AI_DISABLED")
                self.assertEqual(hdrs.get("cache-control"), "private, no-store")
            finally:
                await hc_dis.aclose()

            # 2. Missing auth, bad fields, missing consent, inactive style
            app, hc = self._build_app(backend=backend, dispatcher=_StubDispatcher())
            try:
                sc_unauth, _, _ = await _call_json(app, "POST", base_url, json_body=self._valid_body())
                self.assertEqual(sc_unauth, 401)

                for bad_key in ("user_id", "provider", "model", "storage_path", "image_url", "prompt", "task_name", "api_key"):
                    sc_bad, _, _ = await _call_json(
                        app,
                        "POST",
                        base_url,
                        headers={"Authorization": f"Bearer {token_a}", "Idempotency-Key": "idem-bad-01"},
                        json_body=self._valid_body(**{bad_key: "injected"}),
                    )
                    self.assertEqual(sc_bad, 422, msg=f"Extra key {bad_key} must fail")

                sc_noc, _, d_noc = await _call_json(
                    app,
                    "POST",
                    base_url,
                    headers={"Authorization": f"Bearer {token_a}", "Idempotency-Key": "idem-noc-01"},
                    json_body=self._valid_body(consent_confirmed=False),
                )
                self.assertEqual(sc_noc, 403)
                self.assertEqual(d_noc["error"]["code"], "CONSENT_REQUIRED")

                sc_sty, _, _ = await _call_json(
                    app,
                    "POST",
                    base_url,
                    headers={"Authorization": f"Bearer {token_a}", "Idempotency-Key": "idem-sty-01"},
                    json_body=self._valid_body(interior_style_id=DEFAULT_INACTIVE_STYLE_ID),
                )
                self.assertEqual(sc_sty, 422)
            finally:
                await hc.aclose()

            # 3. Missing source image -> 422 ROOM_IMAGE_REQUIRED; archived project -> 403
            pid_noimg, rid_noimg = self._seed_room_with_version(backend, with_image=False)
            pid_arch, rid_arch = self._seed_room_with_version(backend, status="archived")
            app2, hc2 = self._build_app(backend=backend, dispatcher=_StubDispatcher())
            try:
                sc_ni, _, d_ni = await _call_json(
                    app2,
                    "POST",
                    f"/api/v1/projects/{pid_noimg}/rooms/{rid_noimg}/generations",
                    headers={"Authorization": f"Bearer {token_a}", "Idempotency-Key": "idem-noimg-01"},
                    json_body=self._valid_body(),
                )
                self.assertEqual(sc_ni, 422)
                self.assertEqual(d_ni["error"]["code"], "ROOM_IMAGE_REQUIRED")

                sc_ar, _, d_ar = await _call_json(
                    app2,
                    "POST",
                    f"/api/v1/projects/{pid_arch}/rooms/{rid_arch}/generations",
                    headers={"Authorization": f"Bearer {token_a}", "Idempotency-Key": "idem-arch-01"},
                    json_body=self._valid_body(),
                )
                self.assertEqual(sc_ar, 403)
                self.assertEqual(d_ar["error"]["code"], "GENERATION_NOT_ALLOWED")
            finally:
                await hc2.aclose()

        asyncio.run(_run())

    def test_submission_idempotency_budget_redis_outage_cancel_and_cross_user_isolation(self) -> None:
        keypair = EphemeralEcKeypair("api-flow-kid")
        token_a = keypair.issue_token(sub=USER_A_ID)
        token_b = keypair.issue_token(sub=USER_B_ID)
        backend = MockWorkflowSupabaseBackend(keypair)
        pid, rid = self._seed_room_with_version(backend)
        base_url = f"/api/v1/projects/{pid}/rooms/{rid}/generations"

        async def _run() -> None:
            dispatcher = _StubDispatcher(fail_enqueue=True)
            app, hc = self._build_app(backend=backend, dispatcher=dispatcher, max_concurrent=1)
            try:
                # Missing spending ceiling -> 429 AI_BUDGET_EXCEEDED
                sc_nb, _, d_nb = await _call_json(
                    app,
                    "POST",
                    base_url,
                    headers={"Authorization": f"Bearer {token_a}", "Idempotency-Key": "idem-flow-01"},
                    json_body=self._valid_body(),
                )
                self.assertEqual(sc_nb, 429)
                self.assertEqual(d_nb["error"]["code"], "AI_BUDGET_EXCEEDED")

                # Provision ceiling -> Redis down still returns 202 with recoverable dispatch_failed state!
                backend.seed_spending_ceiling(user_id=USER_A_ID, max_operations=5, max_concurrent_jobs=2)
                sc_sub, _, sub_data = await _call_json(
                    app,
                    "POST",
                    base_url,
                    headers={"Authorization": f"Bearer {token_a}", "Idempotency-Key": "idem-flow-01"},
                    json_body=self._valid_body(),
                )
                self.assertEqual(sc_sub, 202)
                gen_id = sub_data["generation_id"]
                job_id = sub_data["job_id"]
                self.assertEqual(sub_data["status"], "queued")
                self.assertEqual(sub_data["stage"], "awaiting_worker")
                self.assertEqual(sub_data["dispatch_state"], "dispatch_failed")
                self.assertTrue(sub_data["status_url"].endswith(f"/generations/{gen_id}"))

                # Identical replay returns same generation_id (and retries enqueue safely)
                dispatcher.fail_enqueue = False
                sc_rep, _, d_rep = await _call_json(
                    app,
                    "POST",
                    base_url,
                    headers={"Authorization": f"Bearer {token_a}", "Idempotency-Key": "idem-flow-01"},
                    json_body=self._valid_body(),
                )
                self.assertEqual(sc_rep, 202)
                self.assertEqual(d_rep["generation_id"], gen_id)
                self.assertEqual(d_rep["dispatch_state"], "enqueued")
                self.assertEqual(dispatcher.enqueued, [UUID(job_id)])

                # Conflicting reuse of same key -> 409 IDEMPOTENCY_CONFLICT
                sc_cf, _, d_cf = await _call_json(
                    app,
                    "POST",
                    base_url,
                    headers={"Authorization": f"Bearer {token_a}", "Idempotency-Key": "idem-flow-01"},
                    json_body=self._valid_body(interior_style_id=DEFAULT_ACTIVE_STYLE_ALT_ID),
                )
                self.assertEqual(sc_cf, 409)
                self.assertEqual(d_cf["error"]["code"], "IDEMPOTENCY_CONFLICT")

                # Concurrent limit reached with different key -> 429 GENERATION_LIMIT_REACHED
                sc_lm, hdrs_lm, d_lm = await _call_json(
                    app,
                    "POST",
                    base_url,
                    headers={"Authorization": f"Bearer {token_a}", "Idempotency-Key": "idem-flow-02"},
                    json_body=self._valid_body(),
                )
                self.assertEqual(sc_lm, 429)
                self.assertEqual(d_lm["error"]["code"], "GENERATION_LIMIT_REACHED")
                self.assertIn("retry-after", hdrs_lm)

                # Cross-user access denied (404)
                sc_ot, _, _ = await _call_json(
                    app,
                    "GET",
                    f"{base_url}/{gen_id}",
                    headers={"Authorization": f"Bearer {token_b}"},
                )
                self.assertEqual(sc_ot, 404)

                # Owner paginated history succeeds
                sc_hist, _, d_hist = await _call_json(
                    app,
                    "GET",
                    base_url,
                    headers={"Authorization": f"Bearer {token_a}"},
                    query_string="page=1&limit=10&status=queued&sort_order=desc",
                )
                self.assertEqual(sc_hist, 200)
                self.assertEqual(len(d_hist["items"]), 1)

                # Cancel queued generation -> cancelled + Redis handle cleaned
                sc_can, _, d_can = await _call_json(
                    app,
                    "POST",
                    f"{base_url}/{gen_id}/cancel",
                    headers={"Authorization": f"Bearer {token_a}"},
                )
                self.assertEqual(sc_can, 200)
                self.assertEqual(d_can["status"], "cancelled")
                self.assertTrue(d_can["cancellation_requested"])
                self.assertEqual(dispatcher.cancelled, [UUID(job_id)])

                # Direct client access to workflow tables / spending ceilings / RPCs denied
                for tbl in sorted(_WORKFLOW_TABLES):
                    resp_tbl = await hc.post(
                        f"{TEST_SUPABASE_URL}/rest/v1/{tbl}",
                        headers={"apikey": TEST_PUBLISHABLE_KEY, "Authorization": f"Bearer {token_a}"},
                        json={},
                    )
                    self.assertEqual(resp_tbl.status_code, 403)
                resp_ceil = await hc.get(
                    f"{TEST_SUPABASE_URL}/rest/v1/ai_spending_ceilings",
                    headers={"apikey": TEST_PUBLISHABLE_KEY, "Authorization": f"Bearer {token_a}"},
                )
                self.assertEqual(resp_ceil.status_code, 403)
                for rpc in sorted(_WORKFLOW_RPCS):
                    resp_rpc = await hc.post(
                        f"{TEST_SUPABASE_URL}/rest/v1/rpc/{rpc}",
                        headers={"apikey": TEST_PUBLISHABLE_KEY, "Authorization": f"Bearer {token_a}"},
                        json={},
                    )
                    self.assertEqual(resp_rpc.status_code, 403)
            finally:
                await hc.aclose()

        asyncio.run(_run())

    def test_design_retrieval_hides_non_available_and_signs_available_only(self) -> None:
        keypair = EphemeralEcKeypair("api-design-kid")
        token_a = keypair.issue_token(sub=USER_A_ID)
        token_b = keypair.issue_token(sub=USER_B_ID)
        backend = MockWorkflowSupabaseBackend(keypair)
        pid, rid = self._seed_room_with_version(backend)
        now = backend._utcnow()

        gen_id = str(uuid4())
        ver_id = next(iter(backend.room_image_versions.keys()))
        backend.design_generation_requests[gen_id] = {
            "id": gen_id,
            "user_id": USER_A_ID,
            "project_id": pid,
            "room_id": rid,
            "room_image_version_id": ver_id,
            "room_analysis_id": None,
            "background_job_id": None,
            "interior_style_id": DEFAULT_ACTIVE_STYLE_ID,
            "provider": "deterministic_test",
            "model": "ruumivo-test-image-v1",
            "preference_snapshot": {"interior_style_name": "Modern Indian"},
            "design_plan_snapshot": {},
            "prompt_template_version": "interior-v1.0.0",
            "style_definition_version": "2026-12-17.1",
            "prompt_package_schema_version": "1.0.0",
            "generation_policy_version": "1.0.0",
            "prompt_fingerprint": "a" * 64,
            "requested_output_count": 3,
            "idempotency_key": "design-api-idem",
            "request_fingerprint": "b" * 64,
            "request_status": "completed",
            "provider_request_id": None,
            "is_simulated": True,
            "created_at": now,
            "updated_at": now,
        }

        img_bytes = make_textured_room_bytes(400, 300, fmt="JPEG")
        sha = hashlib.sha256(img_bytes).hexdigest()
        avail_id = str(uuid4())
        rej_id = str(uuid4())
        for idx, (did, pub_status, verified_at) in enumerate(
            [
                (avail_id, "available", now),
                (rej_id, "rejected", now),
                (str(uuid4()), "pending_storage", None),
            ]
        ):
            obj_path = f"{USER_A_ID}/{pid}/{rid}/{gen_id}/{did}.jpg"
            backend.generated_designs[did] = {
                "id": did,
                "generation_request_id": gen_id,
                "user_id": USER_A_ID,
                "project_id": pid,
                "room_id": rid,
                "room_image_version_id": ver_id,
                "output_index": idx,
                "storage_path": obj_path,
                "content_type": "image/jpeg",
                "width": 400,
                "height": 300,
                "size_bytes": len(img_bytes),
                "content_sha256": sha,
                "provider_output_id": None,
                "technical_validation_status": "passed",
                "geometry_validation_status": "accepted" if pub_status == "available" else "rejected",
                "authoritative_geometry_evaluation_id": None,
                "publication_status": pub_status,
                "is_saved": False,
                "is_simulated": True,
                "storage_verified_at": verified_at,
                "deleted_at": None,
                "created_at": now,
                "updated_at": now,
            }
            if pub_status != "pending_storage":
                backend.generated_design_objects[obj_path] = {"bytes": img_bytes, "content_type": "image/jpeg"}

        designs_url = f"/api/v1/projects/{pid}/rooms/{rid}/designs"

        async def _run() -> None:
            app, hc = self._build_app(backend=backend, dispatcher=None)
            try:
                sc_list, _, d_list = await _call_json(
                    app, "GET", designs_url, headers={"Authorization": f"Bearer {token_a}"}
                )
                self.assertEqual(sc_list, 200)
                items = d_list["items"]
                self.assertEqual(len(items), 1)
                self.assertEqual(items[0]["design_id"], avail_id)
                self.assertEqual(items[0]["interior_style"], "Modern Indian")

                # Rejected design is strictly hidden (404)
                sc_rej, _, _ = await _call_json(
                    app, "GET", f"{designs_url}/{rej_id}", headers={"Authorization": f"Bearer {token_a}"}
                )
                self.assertEqual(sc_rej, 404)

                # User B cannot retrieve signed URL for User A's available design
                sc_ob, _, _ = await _call_json(
                    app, "GET", f"{designs_url}/{avail_id}/image", headers={"Authorization": f"Bearer {token_b}"}
                )
                self.assertEqual(sc_ob, 404)

                # User A retrieves short-TTL signed URL with private no-store headers
                sc_img, hdrs_img, d_img = await _call_json(
                    app, "GET", f"{designs_url}/{avail_id}/image", headers={"Authorization": f"Bearer {token_a}"}
                )
                self.assertEqual(sc_img, 200)
                self.assertEqual(hdrs_img.get("cache-control"), "private, no-store")
                self.assertTrue(d_img["signed_url"].startswith("https://"))
                self.assertEqual(d_img["expires_in_seconds"], 300)
            finally:
                await hc.aclose()

        asyncio.run(_run())
