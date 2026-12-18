"""Security, source-revision integrity & geometry summary tests for comparison endpoints (PART 12.10)."""

from __future__ import annotations

import asyncio
import hashlib
import json
from typing import Any
import unittest
from uuid import uuid4

import httpx

from app.core.config import get_settings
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
from tests.room_fixtures import DEFAULT_ACTIVE_STYLE_ID
from tests.storage_fixtures import TEST_SECRET_KEY
from tests.workflow_fixtures import MockWorkflowSupabaseBackend


async def _get_json(
    app: Any,
    path: str,
    *,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict[str, str], dict[str, Any]]:
    status_code, resp_headers, resp_bytes = await invoke_asgi(
        app,
        "GET",
        path,
        headers=list((headers or {}).items()),
    )
    parsed = json.loads(resp_bytes.decode("utf-8")) if resp_bytes else {}
    return status_code, resp_headers, parsed


class DesignComparisonApiTests(unittest.TestCase):
    """Covers /comparison & /source-image authorization, historical revision binding, and geometry safety."""

    def _build_env(self) -> tuple[EphemeralEcKeypair, MockWorkflowSupabaseBackend, Any, httpx.AsyncClient]:
        kp = EphemeralEcKeypair("api-compare-kid")
        backend = MockWorkflowSupabaseBackend(kp)
        settings = get_settings(
            env_file=None,
            app_env="testing",
            supabase_url=TEST_SUPABASE_URL,
            supabase_publishable_key=TEST_PUBLISHABLE_KEY,
            supabase_secret_key=TEST_SECRET_KEY,
        )
        app = create_application(settings)
        http_client = httpx.AsyncClient(transport=httpx.MockTransport(backend.handle_request))
        app.state.supabase_http_client = http_client
        app.state.jwt_verifier = SupabaseJwtVerifier(settings, http_client=http_client)
        return kp, backend, app, http_client

    def _seed_comparison_graph(
        self,
        backend: MockWorkflowSupabaseBackend,
        *,
        user_id: str = USER_A_ID,
        project_status: str = "active",
        publication_status: str = "available",
        design_deleted_at: str | None = None,
        source_deleted_at: str | None = None,
        source_object_present: bool = True,
        with_geometry_eval: bool = True,
        replace_room_with_v2: bool = False,
    ) -> dict[str, str]:
        project = backend.seed_project(user_id=user_id, title="Comparison Study", status=project_status)
        room = backend.seed_room(
            project_id=project["id"],
            name="Living Room",
            room_type="living_room",
            preferred_style_id=DEFAULT_ACTIVE_STYLE_ID,
            budget_min="50000.00",
            budget_max="150000.00",
            currency="INR",
        )
        now = backend._utcnow()

        v1_bytes = make_textured_room_bytes(800, 600, fmt="JPEG")
        v1_path = f"{user_id}/{project['id']}/{room['id']}/{uuid4()}.jpg"
        v1_id = str(uuid4())
        if source_object_present:
            backend.storage_objects[v1_path] = {"bytes": v1_bytes, "content_type": "image/jpeg"}
        backend.room_image_versions[v1_id] = {
            "id": v1_id,
            "room_id": room["id"],
            "project_id": project["id"],
            "user_id": user_id,
            "version_number": 1,
            "storage_path": v1_path,
            "content_type": "image/jpeg",
            "width": 800,
            "height": 600,
            "size_bytes": len(v1_bytes),
            "content_sha256": hashlib.sha256(v1_bytes).hexdigest(),
            "is_legacy_backfill": False,
            "is_current": not replace_room_with_v2,
            "superseded_at": now if replace_room_with_v2 else None,
            "deleted_at": source_deleted_at,
            "created_at": now,
            "updated_at": now,
        }

        v2_path = ""
        if replace_room_with_v2:
            v2_bytes = make_textured_room_bytes(640, 480, fmt="JPEG")
            v2_path = f"{user_id}/{project['id']}/{room['id']}/{uuid4()}.jpg"
            v2_id = str(uuid4())
            backend.storage_objects[v2_path] = {"bytes": v2_bytes, "content_type": "image/jpeg"}
            backend.room_image_versions[v2_id] = {
                "id": v2_id,
                "room_id": room["id"],
                "project_id": project["id"],
                "user_id": user_id,
                "version_number": 2,
                "storage_path": v2_path,
                "content_type": "image/jpeg",
                "width": 640,
                "height": 480,
                "size_bytes": len(v2_bytes),
                "content_sha256": hashlib.sha256(v2_bytes).hexdigest(),
                "is_legacy_backfill": False,
                "is_current": True,
                "superseded_at": None,
                "deleted_at": None,
                "created_at": now,
                "updated_at": now,
            }
            backend.rooms[room["id"]]["original_image_path"] = v2_path
            backend.rooms[room["id"]]["current_image_version_id"] = v2_id
        else:
            backend.rooms[room["id"]]["original_image_path"] = v1_path
            backend.rooms[room["id"]]["current_image_version_id"] = v1_id

        req_id = str(uuid4())
        backend.design_generation_requests[req_id] = {
            "id": req_id,
            "user_id": user_id,
            "project_id": project["id"],
            "room_id": room["id"],
            "room_image_version_id": v1_id,
            "room_analysis_id": None,
            "background_job_id": None,
            "interior_style_id": DEFAULT_ACTIVE_STYLE_ID,
            "provider": "deterministic_test",
            "model": "ruumivo-test-image-v1",
            "preference_snapshot": {
                "interior_style_name": "Modern Indian",
                "interior_style_slug": "modern-indian",
                "redesign_intensity": "balanced_makeover",
                "secret_prompt_must_not_leak": "DO_NOT_EXPOSE",
            },
            "design_plan_snapshot": {},
            "prompt_template_version": "interior-v1.0.0",
            "style_definition_version": "2026-12-17.1",
            "prompt_package_schema_version": "1.0.0",
            "generation_policy_version": "gen-policy-v1",
            "prompt_fingerprint": "a" * 64,
            "requested_output_count": 1,
            "idempotency_key": f"cmp-{uuid4().hex}",
            "request_fingerprint": "b" * 64,
            "request_status": "completed",
            "provider_request_id": None,
            "is_simulated": True,
            "created_at": now,
            "updated_at": now,
        }

        design_id = str(uuid4())
        design_path = f"{user_id}/{project['id']}/{room['id']}/{req_id}/{design_id}.jpg"
        eval_id = str(uuid4()) if with_geometry_eval else None
        backend.generated_designs[design_id] = {
            "id": design_id,
            "generation_request_id": req_id,
            "user_id": user_id,
            "project_id": project["id"],
            "room_id": room["id"],
            "room_image_version_id": v1_id,
            "output_index": 0,
            "storage_path": design_path,
            "content_type": "image/jpeg",
            "width": 800,
            "height": 600,
            "size_bytes": len(v1_bytes),
            "content_sha256": hashlib.sha256(v1_bytes).hexdigest(),
            "provider_output_id": None,
            "technical_validation_status": "passed",
            "geometry_validation_status": "accepted" if with_geometry_eval else "not_evaluated",
            "authoritative_geometry_evaluation_id": eval_id,
            "publication_status": publication_status,
            "is_saved": False,
            "is_simulated": True,
            "storage_verified_at": now,
            "deleted_at": design_deleted_at,
            "created_at": now,
            "updated_at": now,
        }
        if with_geometry_eval and eval_id is not None:
            backend.geometry_evaluations[eval_id] = {
                "id": eval_id,
                "generated_design_id": design_id,
                "user_id": user_id,
                "schema_version": "1.0.0",
                "evaluation_policy_version": "1.0.0",
                "evaluation_method": "deterministic_structured_comparison",
                "acceptance_status": "accepted",
                "provider": None,
                "model": None,
                "provider_request_id": None,
                "evaluation_data": {
                    "evaluated_categories": ["openings", "wall_boundaries", "camera_perspective"],
                    "structural_deviations": [
                        {
                            "category": "wall_boundaries",
                            "severity": "minor",
                        }
                    ],
                    "correspondences": [
                        {"category": "openings", "status": "preserved"},
                        {"category": "ceiling_and_floor", "status": "uncertain"},
                    ],
                    "technical_compatibility": {
                        "aspect_ratio_compatible": True,
                        "orientation_consistent": True,
                        "suspected_cropping": False,
                        "suspected_stretching": False,
                    },
                    "perspective_assessment": {"status": "consistent"},
                    "warnings": ["Verify lighting glare near window."],
                    "limitations": ["2D photo cannot verify physical dimensions."],
                    "disclaimer": "Visual consistency check only.",
                },
                "processing_duration_ms": 12,
                "is_simulated": True,
                "created_at": now,
            }

        return {
            "project_id": project["id"],
            "room_id": room["id"],
            "design_id": design_id,
            "v1_id": v1_id,
            "v1_path": v1_path,
            "v2_path": v2_path,
        }

    def test_historical_source_matching_and_no_v2_substitution(self) -> None:
        async def _run() -> None:
            kp, backend, app, http_client = self._build_env()
            try:
                ids = self._seed_comparison_graph(
                    backend,
                    project_status="archived",
                    replace_room_with_v2=True,
                )
                token_a = kp.issue_token(sub=USER_A_ID)
                base = f"/api/v1/projects/{ids['project_id']}/rooms/{ids['room_id']}/designs/{ids['design_id']}"

                status, hdrs, body = await _get_json(
                    app,
                    f"{base}/comparison",
                    headers={"Authorization": f"Bearer {token_a}"},
                )
                self.assertEqual(status, 200)
                self.assertEqual(hdrs.get("cache-control"), "private, no-store")
                self.assertEqual(body["design"]["interior_style"], "Modern Indian")
                self.assertEqual(body["redesign_intensity"], "balanced_makeover")
                self.assertEqual(body["source_image"]["version_id"], ids["v1_id"])
                self.assertEqual(body["source_image"]["version_number"], 1)
                self.assertEqual(body["source_image"]["availability"], "available")
                self.assertIn(ids["v1_path"], body["source_image"]["signed_url"])
                self.assertNotIn(ids["v2_path"], body["source_image"]["signed_url"])
                # Never leak internal prompt snapshot keys or storage_path
                raw_json = json.dumps(body)
                self.assertNotIn("DO_NOT_EXPOSE", raw_json)
                self.assertNotIn('"storage_path"', raw_json)

                # Verify category mapping without accuracy percentages
                cats = {c["category"]: c["status"] for c in body["geometry"]["categories"]}
                self.assertEqual(cats["openings"], "verified")
                self.assertEqual(cats["wall_boundaries"], "deviation_detected")
                self.assertEqual(cats["camera_perspective"], "verified")
                self.assertEqual(cats["ceiling_and_floor"], "not_evaluated")
                self.assertEqual(cats["fixed_architecture"], "not_evaluated")

                # /source-image refresh must also pin v1
                s_code, s_hdrs, s_body = await _get_json(
                    app,
                    f"{base}/source-image",
                    headers={"Authorization": f"Bearer {token_a}"},
                )
                self.assertEqual(s_code, 200)
                self.assertEqual(s_hdrs.get("cache-control"), "private, no-store")
                self.assertEqual(s_body["source_image_version_id"], ids["v1_id"])
                self.assertIn(ids["v1_path"], s_body["signed_url"])
                self.assertNotIn(ids["v2_path"], s_body["signed_url"])
            finally:
                await http_client.aclose()

        asyncio.run(_run())

    def test_missing_or_deleted_source_never_substitutes_latest_photo(self) -> None:
        async def _run() -> None:
            kp, backend, app, http_client = self._build_env()
            try:
                token_a = kp.issue_token(sub=USER_A_ID)
                # Case 1: v1 row deleted, v2 present on room
                ids_del = self._seed_comparison_graph(
                    backend,
                    source_deleted_at=backend._utcnow(),
                    replace_room_with_v2=True,
                )
                base_del = f"/api/v1/projects/{ids_del['project_id']}/rooms/{ids_del['room_id']}/designs/{ids_del['design_id']}"
                st, _, body = await _get_json(
                    app,
                    f"{base_del}/comparison",
                    headers={"Authorization": f"Bearer {token_a}"},
                )
                self.assertEqual(st, 200)
                self.assertEqual(body["source_image"]["availability"], "unavailable")
                self.assertEqual(body["source_image"]["unavailable_reason"], "source_deleted")
                self.assertIsNone(body["source_image"]["signed_url"])

                st_src, _, _ = await _get_json(
                    app,
                    f"{base_del}/source-image",
                    headers={"Authorization": f"Bearer {token_a}"},
                )
                self.assertEqual(st_src, 404)

                # Case 2: v1 metadata exists, Storage object purged
                ids_miss = self._seed_comparison_graph(
                    backend,
                    source_object_present=False,
                    replace_room_with_v2=True,
                )
                base_miss = f"/api/v1/projects/{ids_miss['project_id']}/rooms/{ids_miss['room_id']}/designs/{ids_miss['design_id']}"
                st2, _, body2 = await _get_json(
                    app,
                    f"{base_miss}/comparison",
                    headers={"Authorization": f"Bearer {token_a}"},
                )
                self.assertEqual(st2, 200)
                self.assertEqual(body2["source_image"]["availability"], "unavailable")
                self.assertEqual(body2["source_image"]["unavailable_reason"], "storage_object_missing")
                self.assertIsNone(body2["source_image"]["signed_url"])
            finally:
                await http_client.aclose()

        asyncio.run(_run())

    def test_authorization_cross_user_publication_and_deleted_design_blocks(self) -> None:
        async def _run() -> None:
            kp, backend, app, http_client = self._build_env()
            try:
                ids = self._seed_comparison_graph(backend, user_id=USER_A_ID)
                base = f"/api/v1/projects/{ids['project_id']}/rooms/{ids['room_id']}/designs/{ids['design_id']}"

                # Unauthenticated -> 401
                st_anon, _, _ = await _get_json(app, f"{base}/comparison")
                self.assertEqual(st_anon, 401)
                st_anon_src, _, _ = await _get_json(app, f"{base}/source-image")
                self.assertEqual(st_anon_src, 401)

                # User B -> 404
                token_b = kp.issue_token(sub=USER_B_ID)
                st_b, _, _ = await _get_json(
                    app,
                    f"{base}/comparison",
                    headers={"Authorization": f"Bearer {token_b}"},
                )
                self.assertEqual(st_b, 404)
                st_b_src, _, _ = await _get_json(
                    app,
                    f"{base}/source-image",
                    headers={"Authorization": f"Bearer {token_b}"},
                )
                self.assertEqual(st_b_src, 404)

                # Wrong room_id -> 404
                token_a = kp.issue_token(sub=USER_A_ID)
                wrong_base = f"/api/v1/projects/{ids['project_id']}/rooms/{uuid4()}/designs/{ids['design_id']}"
                st_wr, _, _ = await _get_json(
                    app,
                    f"{wrong_base}/comparison",
                    headers={"Authorization": f"Bearer {token_a}"},
                )
                self.assertEqual(st_wr, 404)

                # Rejected / private_review / deleted design -> 404
                for pub, del_at in [
                    ("rejected", None),
                    ("private_review", None),
                    ("available", backend._utcnow()),
                ]:
                    alt = self._seed_comparison_graph(
                        backend,
                        publication_status=pub,
                        design_deleted_at=del_at,
                    )
                    alt_base = f"/api/v1/projects/{alt['project_id']}/rooms/{alt['room_id']}/designs/{alt['design_id']}"
                    st_alt, _, _ = await _get_json(
                        app,
                        f"{alt_base}/comparison",
                        headers={"Authorization": f"Bearer {token_a}"},
                    )
                    self.assertEqual(st_alt, 404)
            finally:
                await http_client.aclose()

        asyncio.run(_run())
