"""Offline unit, concurrency, lineage, capability & API tests for Room Customization (PART 14.1)."""

from __future__ import annotations

import unittest
from uuid import UUID, uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.ai.customization.contracts import (
    CUSTOMIZATION_CAPABILITY_MATRIX,
    ArchiveCustomizationSessionRequest,
    CustomizationSessionListResponse,
    CustomizationSessionResponse,
    DesignEditOperationRequest,
    DesignRevisionListResponse,
    DesignRevisionResponse,
    PlacementPreferences,
    SelectCurrentRevisionRequest,
)
from app.ai.customization.services import (
    BaseDesignRecord,
    CustomizationOrchestrator,
    CustomizationSessionService,
    CustomizationValidationService,
    DesignEditRequestService,
    DesignRevisionService,
    build_operation_availability,
)
from app.api.v1.router import api_v1_router
from app.core.config import get_settings
from app.core.errors import AppError, register_exception_handlers
from app.dependencies.auth import get_current_user
from app.schemas.auth import AuthenticatedUser


def _make_user(uid: UUID) -> AuthenticatedUser:
    return AuthenticatedUser(
        user_id=uid,
        email="owner@example.test",
        role="authenticated",
        aal="aal1",
        issuer="https://example.supabase.co/auth/v1",
        session_id=str(uuid4()),
    )


class RoomCustomizationFoundationTests(unittest.TestCase):
    def test_session_creation_reuse_immutability_and_cross_user_isolation(self) -> None:
        settings = get_settings()
        svc = CustomizationSessionService(settings)
        owner = uuid4()
        other = uuid4()
        proj = uuid4()
        room = uuid4()
        design_id = uuid4()
        draft_id = uuid4()

        svc.register_design(
            BaseDesignRecord(id=design_id, user_id=owner, project_id=proj, room_id=room, publication_status="available")
        )
        svc.register_design(
            BaseDesignRecord(id=draft_id, user_id=owner, project_id=proj, room_id=room, publication_status="pending_storage")
        )

        # Inaccessible / unavailable base designs fail cleanly.
        with self.assertRaises(AppError) as ctx_other:
            svc.create_or_reuse_session(user_id=other, base_design_id=design_id)
        self.assertEqual(ctx_other.exception.status_code, 404)

        with self.assertRaises(AppError) as ctx_draft:
            svc.create_or_reuse_session(user_id=owner, base_design_id=draft_id)
        self.assertEqual(ctx_draft.exception.status_code, 400)

        # Create session + immutable initial revision #1; repeat call reuses active session.
        s1 = svc.create_or_reuse_session(user_id=owner, base_design_id=design_id)
        self.assertFalse(s1.reused_existing_session)
        self.assertEqual(s1.version, 1)
        self.assertIsNotNone(s1.current_revision_id)

        s1_reuse = svc.create_or_reuse_session(user_id=owner, base_design_id=design_id)
        self.assertTrue(s1_reuse.reused_existing_session)
        self.assertEqual(s1_reuse.id, s1.id)

        revs = svc.list_revisions(user_id=owner, session_id=s1.id)
        self.assertEqual(len(revs.items), 1)
        r1 = revs.items[0]
        self.assertTrue(r1.is_initial_revision)
        self.assertEqual(r1.revision_number, 1)
        self.assertEqual(r1.generated_design_id, design_id)
        self.assertIsNone(r1.parent_revision_id)
        self.assertEqual(r1.recognition_state, "not_evaluated")

        # Cross-user cannot read session or revisions.
        with self.assertRaises(AppError) as ctx_x:
            svc.get_session(user_id=other, session_id=s1.id)
        self.assertEqual(ctx_x.exception.status_code, 404)

    def test_branching_revisions_occ_conflicts_stale_async_completion_and_archival(self) -> None:
        svc = CustomizationSessionService(get_settings())
        owner, proj, room, other_room = uuid4(), uuid4(), uuid4(), uuid4()
        d1, d2, d3, d_other_room = uuid4(), uuid4(), uuid4(), uuid4()
        for did, r_id in ((d1, room), (d2, room), (d3, room), (d_other_room, other_room)):
            svc.register_design(
                BaseDesignRecord(id=did, user_id=owner, project_id=proj, room_id=r_id, publication_status="available")
            )

        session = svc.create_or_reuse_session(user_id=owner, base_design_id=d1)
        rev1_id = session.current_revision_id
        assert rev1_id is not None

        # Cross-room design cannot be attached to session.
        with self.assertRaises(AppError) as ctx_room:
            svc.append_revision(
                user_id=owner,
                session_id=session.id,
                parent_revision_id=rev1_id,
                generated_design_id=d_other_room,
            )
        self.assertEqual(ctx_room.exception.code, "INVALID_REVISION_DESIGN")

        # Append revision #2 from rev #1; edited revision marks recognition_state=refresh_required.
        rev2, adv2 = svc.append_revision(
            user_id=owner,
            session_id=session.id,
            parent_revision_id=rev1_id,
            generated_design_id=d2,
            advance_current_if_parent_matches=True,
        )
        self.assertTrue(adv2)
        self.assertEqual(rev2.revision_number, 2)
        self.assertEqual(rev2.recognition_state, "refresh_required")

        # Switch back to rev #1 (session version becomes 3).
        cur = svc.get_session(user_id=owner, session_id=session.id)
        self.assertEqual(cur.version, 2)
        switched = svc.select_current_revision(
            user_id=owner, session_id=session.id, revision_id=rev1_id, expected_version=2
        )
        self.assertEqual(switched.version, 3)
        self.assertEqual(switched.current_revision_id, rev1_id)

        # Stale OCC version must fail with 409.
        with self.assertRaises(AppError) as ctx_occ:
            svc.select_current_revision(
                user_id=owner, session_id=session.id, revision_id=rev2.id, expected_version=2
            )
        self.assertEqual(ctx_occ.exception.status_code, 409)

        # Stale async edit completing from rev2 MUST NOT overwrite user's active selection (rev1).
        rev3, adv3 = svc.append_revision(
            user_id=owner,
            session_id=session.id,
            parent_revision_id=rev2.id,
            generated_design_id=d3,
            advance_current_if_parent_matches=True,
        )
        self.assertFalse(adv3)
        self.assertEqual(rev3.revision_number, 3)
        self.assertEqual(svc.get_session(user_id=owner, session_id=session.id).current_revision_id, rev1_id)

        # Archive preserves all revisions and rejects further revision switching.
        archived = svc.archive_session(user_id=owner, session_id=session.id, expected_version=3)
        self.assertEqual(archived.status, "archived")
        self.assertIsNotNone(archived.archived_at)
        self.assertEqual(len(svc.list_revisions(user_id=owner, session_id=session.id).items), 3)
        with self.assertRaises(AppError) as ctx_arch:
            svc.select_current_revision(
                user_id=owner, session_id=session.id, revision_id=rev2.id, expected_version=archived.version
            )
        self.assertEqual(ctx_arch.exception.code, "SESSION_ARCHIVED")

        # Revision event log captured lifecycle accurately.
        event_types = [e.event_type for e in svc.list_events(user_id=owner, session_id=session.id)]
        self.assertIn("session_created", event_types)
        self.assertIn("revision_created", event_types)
        self.assertIn("revision_selected", event_types)
        self.assertIn("session_archived", event_types)

    def test_revision_cycle_prevention(self) -> None:
        session_id = uuid4()
        rev_a = uuid4()
        rev_b = uuid4()
        now_s = CustomizationSessionService(get_settings())
        dummy_user, dummy_design = uuid4(), uuid4()
        # Craft synthetic cycle map directly to test detect_cycle guard.
        from datetime import datetime, timezone

        ts = datetime.now(timezone.utc)
        revs = {
            rev_a: DesignRevisionResponse(
                id=rev_a,
                customization_session_id=session_id,
                parent_revision_id=rev_b,
                generated_design_id=dummy_design,
                revision_number=1,
                revision_status="available",
                is_initial_revision=False,
                recognition_state="refresh_required",
                created_by=dummy_user,
                created_at=ts,
            ),
            rev_b: DesignRevisionResponse(
                id=rev_b,
                customization_session_id=session_id,
                parent_revision_id=rev_a,
                generated_design_id=dummy_design,
                revision_number=2,
                revision_status="available",
                is_initial_revision=False,
                recognition_state="refresh_required",
                created_by=dummy_user,
                created_at=ts,
            ),
        }
        _ = now_s
        with self.assertRaises(AppError) as ctx:
            DesignRevisionService.detect_cycle(
                parent_revision_id=rev_a,
                new_revision_id=rev_b,
                revisions_by_id=revs,
                session_id=session_id,
            )
        self.assertEqual(ctx.exception.code, "REVISION_CYCLE_DETECTED")

    def test_typed_operation_contracts_and_disabled_capabilities(self) -> None:
        session_id, rev_id, obj_id, prod_id = uuid4(), uuid4(), uuid4(), uuid4()

        # Valid replace_furniture payload produces deterministic SHA-256 fingerprint.
        req = DesignEditOperationRequest(
            customization_session_id=session_id,
            source_revision_id=rev_id,
            operation_type="replace_furniture",
            target_object_id=obj_id,
            selected_product_id=prod_id,
            idempotency_key="idem-cust-0001",
            consent_accepted=True,
        )
        fp1 = CustomizationValidationService.fingerprint_request(req)
        fp2 = CustomizationValidationService.fingerprint_request(req)
        self.assertEqual(fp1, fp2)
        self.assertEqual(len(fp1), 64)

        # Invalid operation combinations and arbitrary provider keys rejected.
        with self.assertRaises(ValidationError):
            DesignEditOperationRequest(
                customization_session_id=session_id,
                source_revision_id=rev_id,
                operation_type="remove_furniture",
                target_object_id=obj_id,
                selected_product_id=prod_id,  # forbidden on remove_furniture!
                idempotency_key="idem-cust-0002",
            )
        with self.assertRaises(ValidationError):
            DesignEditOperationRequest(
                customization_session_id=session_id,
                source_revision_id=rev_id,
                operation_type="adjust_furniture_placement",
                target_object_id=obj_id,
                placement_preferences=PlacementPreferences(alignment="left"),
                provider_raw_prompt="override",  # type: ignore[call-arg]
                idempotency_key="idem-cust-0003",
            )

        # All 8 operations default disabled in capability matrix & settings.
        settings = get_settings()
        avail = build_operation_availability(settings)
        self.assertEqual(len(avail), 9)
        self.assertTrue(all(not op.enabled for op in avail))
        self.assertTrue(all(not spec.supported_by_approved_provider for spec in CUSTOMIZATION_CAPABILITY_MATRIX.values()))

        # Even if master flag flipped True, unapproved capability matrix blocks execution.
        orch = CustomizationOrchestrator(settings.model_copy(update={"ai_room_customization_enabled": True}))
        with self.assertRaises(AppError) as ctx_unsp:
            orch.submit_edit(req)
        self.assertEqual(ctx_unsp.exception.status_code, 503)

        with self.assertRaises(AppError) as ctx_prep:
            DesignEditRequestService.prepare_edit_request(
                req, settings=settings, known_object_ids_for_revision={obj_id}
            )
        self.assertEqual(ctx_prep.exception.code, "AI_ROOM_CUSTOMIZATION_DISABLED")

    def test_customization_api_endpoints_auth_occ_no_store_and_fail_closed(self) -> None:
        owner = uuid4()
        other = uuid4()
        proj, room, d1, d2 = uuid4(), uuid4(), uuid4(), uuid4()
        svc = CustomizationSessionService(get_settings())
        svc.register_design(BaseDesignRecord(id=d1, user_id=owner, project_id=proj, room_id=room, publication_status="available"))
        svc.register_design(BaseDesignRecord(id=d2, user_id=owner, project_id=proj, room_id=room, publication_status="available"))

        class _Backend:
            async def create_session(self, *, user_id: UUID, design_id: UUID) -> CustomizationSessionResponse:
                return svc.create_or_reuse_session(user_id=user_id, base_design_id=design_id)

            async def list_sessions(self, *, user_id: UUID) -> CustomizationSessionListResponse:
                return CustomizationSessionListResponse(items=svc.list_sessions(user_id=user_id))

            async def get_session(self, *, user_id: UUID, session_id: UUID) -> CustomizationSessionResponse:
                return svc.get_session(user_id=user_id, session_id=session_id)

            async def list_revisions(self, *, user_id: UUID, session_id: UUID) -> DesignRevisionListResponse:
                return svc.list_revisions(user_id=user_id, session_id=session_id)

            async def get_revision(self, *, user_id: UUID, session_id: UUID, revision_id: UUID) -> DesignRevisionResponse:
                return svc.get_revision(user_id=user_id, session_id=session_id, revision_id=revision_id)

            async def select_current_revision(
                self, *, user_id: UUID, session_id: UUID, payload: SelectCurrentRevisionRequest
            ) -> CustomizationSessionResponse:
                return svc.select_current_revision(
                    user_id=user_id,
                    session_id=session_id,
                    revision_id=payload.revision_id,
                    expected_version=payload.expected_version,
                )

            async def archive_session(
                self, *, user_id: UUID, session_id: UUID, payload: ArchiveCustomizationSessionRequest
            ) -> CustomizationSessionResponse:
                return svc.archive_session(
                    user_id=user_id, session_id=session_id, expected_version=payload.expected_version
                )

        def _app(*, uid: UUID | None, with_backend: bool = True) -> FastAPI:
            app = FastAPI()
            s = get_settings()
            register_exception_handlers(app, s)
            app.include_router(api_v1_router, prefix="/api/v1")
            if with_backend:
                app.state.customization_backend = _Backend()
            if uid is not None:
                async def _u() -> AuthenticatedUser:
                    return _make_user(uid)

                app.dependency_overrides[get_current_user] = _u
            return app

        # Unauthenticated -> 401
        with TestClient(_app(uid=None)) as c:
            self.assertEqual(c.get("/api/v1/customization-sessions").status_code, 401)

        # Missing backend -> 503 fail-closed
        with TestClient(_app(uid=owner, with_backend=False)) as c:
            r503 = c.get("/api/v1/customization-sessions")
            self.assertEqual(r503.status_code, 503)
            self.assertEqual(r503.headers.get("cache-control"), "private, no-store")

        # Full owner lifecycle + no-store headers
        with TestClient(_app(uid=owner)) as c:
            r_create = c.post(f"/api/v1/designs/{d1}/customization-sessions")
            self.assertEqual(r_create.status_code, 201)
            self.assertEqual(r_create.headers.get("cache-control"), "private, no-store")
            sid = r_create.json()["id"]
            rev1_id = r_create.json()["current_revision_id"]

            r_list = c.get("/api/v1/customization-sessions")
            self.assertEqual(r_list.status_code, 200)
            self.assertEqual(len(r_list.json()["items"]), 1)

            r_revs = c.get(f"/api/v1/customization-sessions/{sid}/revisions")
            self.assertEqual(r_revs.status_code, 200)
            self.assertEqual(len(r_revs.json()["items"]), 1)

            r_rev = c.get(f"/api/v1/customization-sessions/{sid}/revisions/{rev1_id}")
            self.assertEqual(r_rev.status_code, 200)

            r_arch = c.post(
                f"/api/v1/customization-sessions/{sid}/archive",
                json={"expected_version": 1},
            )
            self.assertEqual(r_arch.status_code, 200)
            self.assertEqual(r_arch.json()["status"], "archived")

        # Cross-user denied with 404
        with TestClient(_app(uid=other)) as c:
            self.assertEqual(c.get(f"/api/v1/customization-sessions/{sid}").status_code, 404)


if __name__ == "__main__":
    unittest.main()
