"""Security, authorization, consent, archived-project, EXIF, and logging hygiene tests."""

from __future__ import annotations

from datetime import UTC, datetime
import io
import logging
import unittest
from uuid import UUID, uuid4

from PIL import Image

from app.ai.errors import AIInvalidInputError
from app.ai.registry import AIProviderRegistry
from app.ai.room_understanding.instructions import build_room_understanding_instructions
from app.ai.room_understanding.service import (
    RoomAnalysisContext,
    RoomAnalysisService,
)
from app.core.config import get_settings
from app.core.errors import (
    AuthorizationForbiddenError,
    ProjectNotFoundError,
    ProjectStateConflictError,
    RoomImageNotFoundError,
    RoomNotFoundError,
)
from app.core.logging import configure_logging
from app.schemas.projects import ProjectResponse
from app.schemas.rooms import RoomResponse


def _make_jpeg(*, with_exif_gps: bool = False) -> bytes:
    img = Image.new("RGB", (320, 256), color=(236, 230, 220))
    try:
        buf = io.BytesIO()
        if with_exif_gps:
            exif = img.getexif()
            exif[0x010F] = "SecretPhoneModel"
            img.save(buf, format="JPEG", exif=exif.tobytes())
        else:
            img.save(buf, format="JPEG")
        return buf.getvalue()
    finally:
        img.close()


class _CountingImageSource:
    def __init__(self, data: bytes) -> None:
        self._data = data
        self.calls = 0

    async def read_room_image_bytes(self, *, user_id, project_id, room_id, object_path) -> bytes:
        del user_id, project_id, room_id, object_path
        self.calls += 1
        return self._data


class RoomAnalysisSecurityTests(unittest.IsolatedAsyncioTestCase):
    """Enforces Fail-Closed access control, consent checks, EXIF blocking, and zero PII/log leaks."""

    def setUp(self) -> None:
        self.owner_id = UUID("11111111-1111-1111-1111-111111111111")
        self.other_user_id = UUID("99999999-9999-9999-9999-999999999999")
        self.project_id = UUID("22222222-2222-2222-2222-222222222222")
        self.room_id = UUID("33333333-3333-3333-3333-333333333333")
        self.photo_path = f"{self.owner_id}/{self.project_id}/{self.room_id}/{uuid4()}.jpg"
        now = datetime.now(tz=UTC)

        self.project = ProjectResponse(
            id=self.project_id,
            user_id=self.owner_id,
            title="Private Residence",
            description=None,
            status="active",
            created_at=now,
            updated_at=now,
        )
        self.room = RoomResponse(
            id=self.room_id,
            project_id=self.project_id,
            name="Master Bedroom",
            room_type="bedroom",
            original_image_path=self.photo_path,
            preferred_style_id=None,
            budget_min=None,
            budget_max=None,
            currency="INR",
            design_notes="Private user notes that must never leak to vision instructions",
            created_at=now,
            updated_at=now,
        )
        self.settings = get_settings(
            env_file=None,
            app_env="testing",
            ai_enabled=True,
            ai_test_adapters_enabled=True,
            ai_vision_provider="deterministic_test",
            ai_vision_model="ruumivo-test-vision-v1",
        )

    def tearDown(self) -> None:
        configure_logging(level=logging.INFO, app_env="testing")

    async def test_rejects_unauthorized_owner_mismatched_room_archived_missing_image_and_missing_consent(self) -> None:
        source = _CountingImageSource(_make_jpeg())
        registry = AIProviderRegistry(self.settings)
        service = RoomAnalysisService(
            settings=self.settings,
            provider_registry=registry,
            image_source=source,
        )

        # 1. Wrong user owner -> ProjectNotFoundError, 0 storage reads
        with self.assertRaises(ProjectNotFoundError):
            await service.analyze_room(
                RoomAnalysisContext(
                    request_id="req-sec-owner",
                    user_id=self.other_user_id,
                    project=self.project,
                    room=self.room,
                    has_verified_ai_consent=True,
                )
            )

        # 2. Mismatched room project -> RoomNotFoundError
        other_room = self.room.model_copy(
            update={"project_id": UUID("44444444-4444-4444-4444-444444444444")}
        )
        with self.assertRaises(RoomNotFoundError):
            await service.analyze_room(
                RoomAnalysisContext(
                    request_id="req-sec-room",
                    user_id=self.owner_id,
                    project=self.project,
                    room=other_room,
                    has_verified_ai_consent=True,
                )
            )

        # 3. Archived project -> ProjectStateConflictError
        archived_proj = self.project.model_copy(update={"status": "archived"})
        with self.assertRaises(ProjectStateConflictError):
            await service.analyze_room(
                RoomAnalysisContext(
                    request_id="req-sec-arch",
                    user_id=self.owner_id,
                    project=archived_proj,
                    room=self.room,
                    has_verified_ai_consent=True,
                )
            )

        # 4. Missing or non-canonical/remote image path -> RoomImageNotFoundError
        for bad_path in (None, "https://evil.example/room.jpg", "../escape.jpg"):
            no_img_room = self.room.model_copy(update={"original_image_path": bad_path})
            with self.assertRaises(RoomImageNotFoundError):
                await service.analyze_room(
                    RoomAnalysisContext(
                        request_id="req-sec-img",
                        user_id=self.owner_id,
                        project=self.project,
                        room=no_img_room,
                        has_verified_ai_consent=True,
                    )
                )

        # 5. Missing verified AI consent -> AuthorizationForbiddenError (ai_consent_required)
        with self.assertRaises(AuthorizationForbiddenError) as consent_ctx:
            await service.analyze_room(
                RoomAnalysisContext(
                    request_id="req-sec-consent",
                    user_id=self.owner_id,
                    project=self.project,
                    room=self.room,
                    has_verified_ai_consent=False,
                )
            )
        self.assertEqual(consent_ctx.exception.code, "ai_consent_required")
        # Crucial invariant: ZERO storage reads or AI provider calls happened on blocked requests.
        self.assertEqual(source.calls, 0)
        await registry.aclose()

    async def test_rejects_unstripped_exif_metadata_before_ai_provider_call(self) -> None:
        source = _CountingImageSource(_make_jpeg(with_exif_gps=True))
        registry = AIProviderRegistry(self.settings)
        service = RoomAnalysisService(
            settings=self.settings,
            provider_registry=registry,
            image_source=source,
        )
        with self.assertRaises(AIInvalidInputError) as exc_ctx:
            await service.analyze_room(
                RoomAnalysisContext(
                    request_id="req-sec-exif",
                    user_id=self.owner_id,
                    project=self.project,
                    room=self.room,
                    has_verified_ai_consent=True,
                )
            )
        self.assertIn("EXIF", exc_ctx.exception.message)
        self.assertEqual(source.calls, 1)
        await registry.aclose()

    async def test_instructions_and_logs_exclude_user_notes_ids_secrets_and_raw_json(self) -> None:
        instructions = build_room_understanding_instructions(room_type_hint=self.room.room_type)
        self.assertNotIn(str(self.owner_id), instructions)
        self.assertNotIn(self.room.design_notes or "", instructions)
        self.assertNotIn(self.photo_path, instructions)
        self.assertIn("user_selected_room_type=bedroom", instructions)

        stream = io.StringIO()
        configure_logging(level=logging.INFO, app_env="testing", stream=stream)
        registry = AIProviderRegistry(self.settings)
        service = RoomAnalysisService(
            settings=self.settings,
            provider_registry=registry,
            image_source=_CountingImageSource(_make_jpeg()),
        )
        await service.analyze_room(
            RoomAnalysisContext(
                request_id="req-sec-log",
                user_id=self.owner_id,
                project=self.project,
                room=self.room,
                has_verified_ai_consent=True,
            )
        )
        log_output = stream.getvalue()
        self.assertIn("Room understanding analysis completed", log_output)
        self.assertNotIn("Primary rear wall plane", log_output)
        self.assertNotIn(self.room.design_notes or "", log_output)
        self.assertNotIn(self.photo_path, log_output)
        await registry.aclose()
