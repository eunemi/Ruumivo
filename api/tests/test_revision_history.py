"""Offline tests for Design Revision History, Undo/Redo, Branching & Restoration (PART 14.6)."""

from __future__ import annotations

from datetime import datetime, timezone
import unittest
from uuid import UUID, uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.ai.customization.history import (
    RevisionBranchService,
    RevisionEvaluationMeta,
    RevisionHistoryService,
    RevisionNavigationService,
    RevisionRestorationService,
)
from app.ai.customization.services import BaseDesignRecord, CustomizationSessionService
from app.api.v1.router import api_v1_router
from app.core.config import get_settings
from app.core.errors import AppError, register_exception_handlers
from app.dependencies.auth import get_current_user
from app.schemas.auth import AuthenticatedUser


def _fixture():
    settings = get_settings().model_copy(update={"app_env": "testing"})
    sessions = CustomizationSessionService(settings)
    owner, other, proj, room = uuid4(), uuid4(), uuid4(), uuid4()
    designs = [uuid4() for _ in range(6)]
    for d in designs:
        sessions.register_design(
            BaseDesignRecord(id=d, user_id=owner, project_id=proj, room_id=room, publication_status="available")
        )
    sess = sessions.create_or_reuse_session(user_id=owner, base_design_id=designs[0])
    rev1_id = sess.current_revision_id
    assert rev1_id is not None

    history = RevisionHistoryService(sessions)
    branches = RevisionBranchService(history)
    nav = RevisionNavigationService(sessions, history)
    restore = RevisionRestorationService(nav)
    return {
        "settings": settings,
        "sessions": sessions,
        "history": history,
        "branches": branches,
        "nav": nav,
        "restore": restore,
        "owner": owner,
        "other": other,
        "designs": designs,
        "sess": sess,
        "rev1_id": rev1_id,
    }


class TestRevisionHistoryAndUndoRedo(unittest.TestCase):
    def test_undo_redo_branching_restoration_and_events(self) -> None:
        fx = _fixture()
        s = fx["sessions"]
        h = fx["history"]
        nav = fx["nav"]
        restore = fx["restore"]
        owner, sid, r1 = fx["owner"], fx["sess"].id, fx["rev1_id"]

        # Undo at initial revision disabled / rejected.
        st1 = nav.get_navigation_state(user_id=owner, session_id=sid)
        self.assertFalse(st1.undo_available)
        self.assertFalse(st1.redo_available)
        with self.assertRaises(AppError) as u_exc:
            nav.undo(user_id=owner, session_id=sid, expected_version=st1.session_version)
        self.assertEqual(u_exc.exception.code, "UNDO_UNAVAILABLE")

        # Create rev2 (replace) and rev3 (color) linearly.
        r2, adv2 = s.append_revision(
            user_id=owner, session_id=sid, parent_revision_id=r1,
            generated_design_id=fx["designs"][1], advance_current_if_parent_matches=True,
        )
        self.assertTrue(adv2)
        h.register_revision_meta(r2.id, RevisionEvaluationMeta(operation_type="replace_furniture", geometry_evaluation_status="accepted"))

        r3, adv3 = s.append_revision(
            user_id=owner, session_id=sid, parent_revision_id=r2.id,
            generated_design_id=fx["designs"][2], advance_current_if_parent_matches=True,
        )
        self.assertTrue(adv3)
        h.register_revision_meta(r3.id, RevisionEvaluationMeta(operation_type="change_color", geometry_evaluation_status="accepted"))

        # Rejected revision MUST be excluded from eligible redo/undo targets.
        r_bad, adv_bad = s.append_revision(
            user_id=owner, session_id=sid, parent_revision_id=r3.id,
            generated_design_id=fx["designs"][3], revision_status="rejected",
            advance_current_if_parent_matches=True,
        )
        self.assertFalse(adv_bad)
        st_cur = nav.get_navigation_state(user_id=owner, session_id=sid)
        self.assertFalse(st_cur.redo_available)

        # Undo rev3 -> rev2 -> rev1 (zero duplicates, remembers active redo path).
        u1 = nav.undo(user_id=owner, session_id=sid, expected_version=st_cur.session_version)
        self.assertEqual(u1.session.current_revision_id, r2.id)
        self.assertEqual(u1.event_type, "revision_undone")
        self.assertFalse(u1.credits_refunded)
        self.assertFalse(u1.paid_ai_triggered)

        # Create alternative branch rev5 from rev2 while current is rev2.
        r5, adv5 = s.append_revision(
            user_id=owner, session_id=sid, parent_revision_id=r2.id,
            generated_design_id=fx["designs"][4], advance_current_if_parent_matches=False,
        )
        self.assertFalse(adv5)
        h.register_revision_meta(r5.id, RevisionEvaluationMeta(operation_type="change_texture"))

        # Because we undid from r3 -> r2, active path remembers r3 cleanly.
        st_r2 = nav.get_navigation_state(user_id=owner, session_id=sid)
        self.assertEqual(len(st_r2.eligible_child_revisions), 2)
        self.assertEqual(st_r2.redo_target_revision_id, r3.id)
        self.assertFalse(st_r2.redo_ambiguous)

        # Redo with invalid target rejected.
        with self.assertRaises(AppError) as bad_redo:
            nav.redo(user_id=owner, session_id=sid, expected_version=st_r2.session_version, target_revision_id=r_bad.id)
        self.assertEqual(bad_redo.exception.code, "INVALID_REDO_TARGET")

        # Explicit branch redo to r5 succeeds and preserves r3!
        red5 = nav.redo(user_id=owner, session_id=sid, expected_version=st_r2.session_version, target_revision_id=r5.id)
        self.assertEqual(red5.session.current_revision_id, r5.id)
        self.assertEqual(red5.event_type, "revision_redone")

        # Background edit completing on r2 while user is on r5 MUST NOT overwrite r5!
        r6, adv6 = s.append_revision(
            user_id=owner, session_id=sid, parent_revision_id=r2.id,
            generated_design_id=fx["designs"][5], advance_current_if_parent_matches=True,
        )
        self.assertFalse(adv6)
        self.assertEqual(s.get_session(user_id=owner, session_id=sid).current_revision_id, r5.id)

        # Restore historical rev1 with stale expected_version -> 409 conflict.
        with self.assertRaises(AppError) as stale_exc:
            restore.restore_revision(user_id=owner, session_id=sid, revision_id=r1, expected_version=1)
        self.assertEqual(stale_exc.exception.code, "SESSION_VERSION_CONFLICT")

        # Restore rev1 cleanly with current version.
        restored = restore.restore_revision(
            user_id=owner, session_id=sid, revision_id=r1, expected_version=red5.session.version
        )
        self.assertEqual(restored.session.current_revision_id, r1)
        self.assertEqual(restored.event_type, "revision_restored")

        # Revision tree preserves ALL nodes including r3, r5, r6, and r_bad.
        tree = fx["branches"].get_revision_tree(user_id=owner, session_id=sid)
        self.assertEqual(tree.total_nodes, 6)
        self.assertFalse(tree.paid_ai_triggered)

        # Paginated history has deterministic operation descriptions.
        page = h.list_history(user_id=owner, session_id=sid, offset=0, limit=3)
        self.assertEqual(page.total_count, 6)
        self.assertTrue(page.has_more)
        self.assertEqual(page.items[0].operation_description, "Initial AI-generated design")
        self.assertEqual(page.items[1].operation_description, "Furniture replacement")
        self.assertEqual(page.items[2].operation_description, "Color customization")

        # Unavailable image blocks restoration without substituting another image.
        h.register_revision_meta(r6.id, RevisionEvaluationMeta(image_available_override=False))
        with self.assertRaises(AppError) as gone_exc:
            restore.restore_revision(
                user_id=owner, session_id=sid, revision_id=r6.id, expected_version=restored.session.version
            )
        self.assertEqual(gone_exc.exception.code, "REVISION_IMAGE_UNAVAILABLE")

        # Cross-user access blocked cleanly with 404.
        with self.assertRaises(AppError):
            nav.get_navigation_state(user_id=fx["other"], session_id=sid)

    def test_ambiguous_redo_requires_explicit_branch_and_endpoints_fail_closed(self) -> None:
        fx = _fixture()
        s, h, nav = fx["sessions"], fx["history"], fx["nav"]
        owner, sid, r1 = fx["owner"], fx["sess"].id, fx["rev1_id"]
        s.append_revision(user_id=owner, session_id=sid, parent_revision_id=r1, generated_design_id=fx["designs"][1])
        s.append_revision(user_id=owner, session_id=sid, parent_revision_id=r1, generated_design_id=fx["designs"][2])

        st = nav.get_navigation_state(user_id=owner, session_id=sid)
        self.assertTrue(st.redo_ambiguous)
        self.assertIsNone(st.redo_target_revision_id)
        with self.assertRaises(AppError) as amb_exc:
            nav.redo(user_id=owner, session_id=sid, expected_version=st.session_version)
        self.assertEqual(amb_exc.exception.code, "REDO_BRANCH_AMBIGUOUS")

        class _Backend:
            async def list_history(self, *, user_id, session_id, offset, limit):
                return h.list_history(user_id=user_id, session_id=session_id, offset=offset, limit=limit)

            async def get_revision_tree(self, *, user_id, session_id, root_revision_id, max_depth, max_nodes):
                return fx["branches"].get_revision_tree(
                    user_id=user_id, session_id=session_id, root_revision_id=root_revision_id,
                    max_depth=max_depth, max_nodes=max_nodes,
                )

            async def get_navigation_state(self, *, user_id, session_id):
                return nav.get_navigation_state(user_id=user_id, session_id=session_id)

            async def undo(self, *, user_id, session_id, payload):
                return nav.undo(user_id=user_id, session_id=session_id, expected_version=payload.expected_version)

            async def redo(self, *, user_id, session_id, payload):
                return nav.redo(
                    user_id=user_id, session_id=session_id,
                    expected_version=payload.expected_version, target_revision_id=payload.target_revision_id,
                )

        def _app(*, injected: bool, uid: UUID | None) -> FastAPI:
            app = FastAPI()
            app.state.settings = fx["settings"]
            register_exception_handlers(app, fx["settings"])
            app.include_router(api_v1_router, prefix="/api/v1")
            if injected:
                app.state.revision_history_backend = _Backend()
            if uid is not None:
                async def _u() -> AuthenticatedUser:
                    return AuthenticatedUser(
                        user_id=uid, email="u@example.test", role="authenticated",
                        aal="aal1", issuer="https://example.supabase.co/auth/v1", session_id=str(uuid4()),
                    )
                app.dependency_overrides[get_current_user] = _u
            return app

        with TestClient(_app(injected=False, uid=owner)) as c:
            self.assertEqual(c.get(f"/api/v1/customization-sessions/{sid}/navigation-state").status_code, 503)
        with TestClient(_app(injected=True, uid=None)) as c:
            self.assertEqual(c.get(f"/api/v1/customization-sessions/{sid}/revision-tree").status_code, 401)
        with TestClient(_app(injected=True, uid=owner)) as c:
            r_tree = c.get(f"/api/v1/customization-sessions/{sid}/revision-tree")
            self.assertEqual(r_tree.status_code, 200)
            self.assertEqual(r_tree.headers.get("cache-control"), "private, no-store")
            self.assertEqual(r_tree.json()["total_nodes"], 3)
            r_nav = c.get(f"/api/v1/customization-sessions/{sid}/navigation-state")
            self.assertEqual(r_nav.status_code, 200)
            self.assertTrue(r_nav.json()["redo_ambiguous"])
            r_amb = c.post(f"/api/v1/customization-sessions/{sid}/redo", json={"expected_version": st.session_version})
            self.assertEqual(r_amb.status_code, 409)
            self.assertEqual(r_amb.json()["error"]["code"], "REDO_BRANCH_AMBIGUOUS")


if __name__ == "__main__":
    unittest.main()
