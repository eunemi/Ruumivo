"""Offline unit, security, staleness & API tests for Interactive Furniture Selection (PART 14.2)."""

from __future__ import annotations

from datetime import datetime, timezone
import unittest
from uuid import UUID, uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.ai.customization.contracts import (
    FurnitureSelectionValidationRequest,
    FurnitureSelectionValidationResponse,
)
from app.ai.customization.services import (
    BaseDesignRecord,
    CustomizationSessionService,
    FurnitureSelectionContextValidator,
)
from app.ai.furniture_recognition.contracts import (
    DetectedFurnitureObject,
    NormalizedBoundingBox,
)
from app.api.v1.router import api_v1_router
from app.core.config import get_settings
from app.core.errors import AppError, register_exception_handlers
from app.dependencies.auth import get_current_user
from app.schemas.auth import AuthenticatedUser
from app.services.public_catalogue import _Snapshot


def _build_selection_fixture():
    settings = get_settings()
    svc = CustomizationSessionService(settings)
    owner = uuid4()
    other = uuid4()
    proj = uuid4()
    room = uuid4()
    d1, d2 = uuid4(), uuid4()
    svc.register_design(BaseDesignRecord(id=d1, user_id=owner, project_id=proj, room_id=room, publication_status="available"))
    svc.register_design(BaseDesignRecord(id=d2, user_id=owner, project_id=proj, room_id=room, publication_status="available"))
    session = svc.create_or_reuse_session(user_id=owner, base_design_id=d1)
    rev1_id = session.current_revision_id
    assert rev1_id is not None
    rev1 = svc.get_revision(user_id=owner, session_id=session.id, revision_id=rev1_id)

    prod_id, var_id, other_var_id = uuid4(), uuid4(), uuid4()
    img_ok_id, img_revoked_id = uuid4(), uuid4()
    now = datetime.now(timezone.utc)
    snap = _Snapshot(
        now=now,
        active_cats={},
        active_brands={},
        active_styles={},
        active_retailers={},
        domains_by_retailer={},
        products=[{"id": str(prod_id), "slug": "teak-sofa", "name": "Teak Sofa", "category_id": str(uuid4())}],
        variants_by_product={str(prod_id): [{"id": str(var_id), "variant_name": "Natural Oak"}]},
        images_by_product={
            str(prod_id): [
                {"id": str(img_ok_id), "media_status": "ready", "is_public_eligible": True, "rights_status": "owned"},
                {"id": str(img_revoked_id), "media_status": "ready", "is_public_eligible": False, "rights_status": "revoked"},
            ]
        },
        offers_by_product={},  # Retailer offer NOT required merely to pick visual reference!
        styles_by_product={},
        rooms_by_product={},
        attr_defs={},
        prod_attrs_by_product={},
    )
    obj = DetectedFurnitureObject(
        object_id="sofa-1",
        object_label="Sofa",
        bounding_box=NormalizedBoundingBox(x=0.1, y=0.3, width=0.5, height=0.4),
    )
    return {
        "settings": settings,
        "svc": svc,
        "owner": owner,
        "other": other,
        "d1": d1,
        "d2": d2,
        "session": session,
        "rev1": rev1,
        "snap": snap,
        "prod_id": prod_id,
        "var_id": var_id,
        "other_var_id": other_var_id,
        "img_ok_id": img_ok_id,
        "img_revoked_id": img_revoked_id,
        "objs": {"sofa-1": obj},
    }


class InteractiveFurnitureSelectionTests(unittest.TestCase):
    def test_recognized_and_manual_selection_contract_rules(self) -> None:
        rev_id, design_id = uuid4(), uuid4()

        # Manual region requires bbox >= 0.04 and NO recognized_object_id.
        with self.assertRaises(ValidationError):
            FurnitureSelectionValidationRequest(
                source_revision_id=rev_id,
                generated_design_id=design_id,
                source_image_identity="rev-00001111",
                selection_type="manual_region",
                recognized_object_id="sofa-1",
                normalized_bounding_box=NormalizedBoundingBox(x=0.1, y=0.1, width=0.2, height=0.2),
            )
        with self.assertRaises(ValidationError):
            FurnitureSelectionValidationRequest(
                source_revision_id=rev_id,
                generated_design_id=design_id,
                source_image_identity="rev-00001111",
                selection_type="manual_region",
                normalized_bounding_box=NormalizedBoundingBox(x=0.1, y=0.1, width=0.01, height=0.2),
            )
        # Arbitrary storage path field forbidden.
        with self.assertRaises(ValidationError):
            FurnitureSelectionValidationRequest(
                source_revision_id=rev_id,
                generated_design_id=design_id,
                source_image_identity="rev-00001111",
                selection_type="recognized_object",
                recognized_object_id="sofa-1",
                storage_path="private/evil.png",  # type: ignore[call-arg]
            )

    def test_validator_handles_valid_visual_ref_manual_stale_and_ineligible_cases(self) -> None:
        fx = _build_selection_fixture()
        # 1. Valid recognized selection with visual reference product/variant/image (NO offer needed).
        res = FurnitureSelectionContextValidator.validate_context(
            user_id=fx["owner"],
            session=fx["session"],
            revision=fx["rev1"],
            expected_source_image_identity="rev-img-123456",
            recognized_objects_by_id=fx["objs"],
            snap=fx["snap"],
            settings=fx["settings"],
            payload=FurnitureSelectionValidationRequest(
                source_revision_id=fx["rev1"].id,
                generated_design_id=fx["d1"],
                source_image_identity="rev-img-123456",
                selection_type="recognized_object",
                recognized_object_id="sofa-1",
                selected_product_id=fx["prod_id"],
                selected_variant_id=fx["var_id"],
                selected_reference_image_id=fx["img_ok_id"],
                requested_operation="replace_furniture",
            ),
        )
        self.assertTrue(res.valid)
        self.assertFalse(res.paid_ai_triggered)
        self.assertIsNotNone(res.selection_context.normalized_bounding_box)
        self.assertTrue(any("not yet inserted" in w for w in res.warnings))
        self.assertTrue(any("disabled" in w.lower() for w in res.warnings))

        # 2. Valid manual rectangular region emits explicit user-defined warning.
        res_man = FurnitureSelectionContextValidator.validate_context(
            user_id=fx["owner"],
            session=fx["session"],
            revision=fx["rev1"],
            expected_source_image_identity="rev-img-123456",
            recognized_objects_by_id={},
            snap=fx["snap"],
            settings=fx["settings"],
            payload=FurnitureSelectionValidationRequest(
                source_revision_id=fx["rev1"].id,
                generated_design_id=fx["d1"],
                source_image_identity="rev-img-123456",
                selection_type="manual_region",
                normalized_bounding_box=NormalizedBoundingBox(x=0.2, y=0.2, width=0.25, height=0.25),
            ),
        )
        self.assertTrue(res_man.valid)
        self.assertTrue(any("not an AI-recognized object" in w for w in res_man.warnings))

        # 3. Cross-user denied -> 404
        with self.assertRaises(AppError) as c_user:
            FurnitureSelectionContextValidator.validate_context(
                user_id=fx["other"],
                session=fx["session"],
                revision=fx["rev1"],
                expected_source_image_identity="rev-img-123456",
                recognized_objects_by_id=fx["objs"],
                snap=fx["snap"],
                settings=fx["settings"],
                payload=FurnitureSelectionValidationRequest(
                    source_revision_id=fx["rev1"].id,
                    generated_design_id=fx["d1"],
                    source_image_identity="rev-img-123456",
                    selection_type="recognized_object",
                    recognized_object_id="sofa-1",
                ),
            )
        self.assertEqual(c_user.exception.status_code, 404)

        # 4. Cross-revision object ID -> 400 OBJECT_NOT_IN_REVISION
        with self.assertRaises(AppError) as c_obj:
            FurnitureSelectionContextValidator.validate_context(
                user_id=fx["owner"],
                session=fx["session"],
                revision=fx["rev1"],
                expected_source_image_identity="rev-img-123456",
                recognized_objects_by_id=fx["objs"],
                snap=fx["snap"],
                settings=fx["settings"],
                payload=FurnitureSelectionValidationRequest(
                    source_revision_id=fx["rev1"].id,
                    generated_design_id=fx["d1"],
                    source_image_identity="rev-img-123456",
                    selection_type="recognized_object",
                    recognized_object_id="chair-other-rev",
                ),
            )
        self.assertEqual(c_obj.exception.code, "OBJECT_NOT_IN_REVISION")

        # 5. Revoked reference image -> 400 UNAUTHORIZED_REFERENCE_IMAGE; wrong variant -> INVALID_PRODUCT_VARIANT
        with self.assertRaises(AppError) as c_img:
            FurnitureSelectionContextValidator.validate_context(
                user_id=fx["owner"],
                session=fx["session"],
                revision=fx["rev1"],
                expected_source_image_identity="rev-img-123456",
                recognized_objects_by_id=fx["objs"],
                snap=fx["snap"],
                settings=fx["settings"],
                payload=FurnitureSelectionValidationRequest(
                    source_revision_id=fx["rev1"].id,
                    generated_design_id=fx["d1"],
                    source_image_identity="rev-img-123456",
                    selection_type="recognized_object",
                    recognized_object_id="sofa-1",
                    selected_product_id=fx["prod_id"],
                    selected_variant_id=fx["var_id"],
                    selected_reference_image_id=fx["img_revoked_id"],
                ),
            )
        self.assertEqual(c_img.exception.code, "UNAUTHORIZED_REFERENCE_IMAGE")

        with self.assertRaises(AppError) as c_var:
            FurnitureSelectionContextValidator.validate_context(
                user_id=fx["owner"],
                session=fx["session"],
                revision=fx["rev1"],
                expected_source_image_identity="rev-img-123456",
                recognized_objects_by_id=fx["objs"],
                snap=fx["snap"],
                settings=fx["settings"],
                payload=FurnitureSelectionValidationRequest(
                    source_revision_id=fx["rev1"].id,
                    generated_design_id=fx["d1"],
                    source_image_identity="rev-img-123456",
                    selection_type="recognized_object",
                    recognized_object_id="sofa-1",
                    selected_product_id=fx["prod_id"],
                    selected_variant_id=fx["other_var_id"],
                ),
            )
        self.assertEqual(c_var.exception.code, "INVALID_PRODUCT_VARIANT")

        # 6. Stale revision after advancing session -> 409 STALE_REVISION_SELECTION
        rev2, _ = fx["svc"].append_revision(
            user_id=fx["owner"],
            session_id=fx["session"].id,
            parent_revision_id=fx["rev1"].id,
            generated_design_id=fx["d2"],
            advance_current_if_parent_matches=True,
        )
        updated_session = fx["svc"].get_session(user_id=fx["owner"], session_id=fx["session"].id)
        with self.assertRaises(AppError) as c_stale:
            FurnitureSelectionContextValidator.validate_context(
                user_id=fx["owner"],
                session=updated_session,
                revision=fx["rev1"],
                expected_source_image_identity="rev-img-123456",
                recognized_objects_by_id=fx["objs"],
                snap=fx["snap"],
                settings=fx["settings"],
                payload=FurnitureSelectionValidationRequest(
                    source_revision_id=fx["rev1"].id,
                    generated_design_id=fx["d1"],
                    source_image_identity="rev-img-123456",
                    selection_type="recognized_object",
                    recognized_object_id="sofa-1",
                ),
            )
        self.assertEqual(c_stale.exception.code, "STALE_REVISION_SELECTION")

        # 7. Newly edited revision with recognition_state='refresh_required' returns valid=False!
        res_edit_stale = FurnitureSelectionContextValidator.validate_context(
            user_id=fx["owner"],
            session=updated_session,
            revision=rev2,
            expected_source_image_identity="rev-img-rev2-99",
            recognized_objects_by_id=fx["objs"],
            snap=fx["snap"],
            settings=fx["settings"],
            payload=FurnitureSelectionValidationRequest(
                source_revision_id=rev2.id,
                generated_design_id=fx["d2"],
                source_image_identity="rev-img-rev2-99",
                selection_type="recognized_object",
                recognized_object_id="sofa-1",
            ),
        )
        self.assertFalse(res_edit_stale.valid)
        self.assertTrue(len(res_edit_stale.stale_reasons) > 0)

    def test_selection_validate_endpoint_auth_503_and_200(self) -> None:
        fx = _build_selection_fixture()

        class _SelBackend:
            async def validate_selection(
                self, *, user_id: UUID, session_id: UUID, payload: FurnitureSelectionValidationRequest
            ) -> FurnitureSelectionValidationResponse:
                _ = session_id
                return FurnitureSelectionContextValidator.validate_context(
                    user_id=user_id,
                    session=fx["session"],
                    revision=fx["rev1"],
                    expected_source_image_identity="rev-img-123456",
                    recognized_objects_by_id=fx["objs"],
                    snap=fx["snap"],
                    settings=fx["settings"],
                    payload=payload,
                )

        body = {
            "source_revision_id": str(fx["rev1"].id),
            "generated_design_id": str(fx["d1"]),
            "source_image_identity": "rev-img-123456",
            "selection_type": "recognized_object",
            "recognized_object_id": "sofa-1",
        }

        def _app(*, uid: UUID | None, with_be: bool = True) -> FastAPI:
            app = FastAPI()
            register_exception_handlers(app, fx["settings"])
            app.include_router(api_v1_router, prefix="/api/v1")
            if with_be:
                app.state.selection_validation_backend = _SelBackend()
            if uid is not None:
                async def _u() -> AuthenticatedUser:
                    return AuthenticatedUser(
                        user_id=uid,
                        email="u@example.test",
                        role="authenticated",
                        aal="aal1",
                        issuer="https://example.supabase.co/auth/v1",
                        session_id=str(uuid4()),
                    )

                app.dependency_overrides[get_current_user] = _u
            return app

        with TestClient(_app(uid=None)) as c:
            self.assertEqual(
                c.post(f"/api/v1/customization-sessions/{fx['session'].id}/selection/validate", json=body).status_code,
                401,
            )
        with TestClient(_app(uid=fx["owner"], with_be=False)) as c:
            r503 = c.post(f"/api/v1/customization-sessions/{fx['session'].id}/selection/validate", json=body)
            self.assertEqual(r503.status_code, 503)
            self.assertEqual(r503.headers.get("cache-control"), "private, no-store")
        with TestClient(_app(uid=fx["owner"])) as c:
            r200 = c.post(f"/api/v1/customization-sessions/{fx['session'].id}/selection/validate", json=body)
            self.assertEqual(r200.status_code, 200)
            self.assertEqual(r200.headers.get("cache-control"), "private, no-store")
            self.assertFalse(r200.json()["paid_ai_triggered"])


if __name__ == "__main__":
    unittest.main()
