"""Unit tests for Room schemas, Decimal budgets, room types, currencies, and query/path guards."""

import asyncio
from decimal import Decimal
import json
import unittest

from pydantic import ValidationError

from app.core.config import get_settings
from app.core.security import SupabaseJwtVerifier
from app.main import create_application
from app.schemas.rooms import ROOM_TYPES, RoomCreate, RoomUpdate
from tests.asgi_helpers import invoke_asgi
from tests.jwt_fixtures import (
    TEST_PUBLISHABLE_KEY,
    TEST_SUPABASE_URL,
    USER_A_ID,
    EphemeralEcKeypair,
    make_jwks_async_client,
)
from tests.room_fixtures import DEFAULT_ACTIVE_STYLE_ID, MockRoomsSupabaseBackend


class RoomSchemaValidationTests(unittest.TestCase):
    """Validates RoomCreate and RoomUpdate field constraints cleanly."""

    def test_valid_room_create_trims_and_quantizes_decimals(self) -> None:
        payload = RoomCreate(
            name="  बैठक / Main Living Room  ",
            room_type="living_room",
            preferred_style_id=DEFAULT_ACTIVE_STYLE_ID,
            budget_min=25000,
            budget_max="75000.5",
            currency="INR",
            design_notes="   Warm teak wood & natural linen   ",
        )
        self.assertEqual(payload.name, "बैठक / Main Living Room")
        self.assertEqual(payload.budget_min, Decimal("25000.00"))
        self.assertEqual(payload.budget_max, Decimal("75000.50"))
        self.assertEqual(payload.currency, "INR")
        self.assertEqual(payload.design_notes, "Warm teak wood & natural linen")

    def test_zero_budget_and_equal_bounds_and_blank_notes_supported(self) -> None:
        payload = RoomCreate(
            name="Studio Desk Nook",
            room_type="home_office",
            budget_min=0,
            budget_max="0.00",
            design_notes="   ",
        )
        self.assertEqual(payload.budget_min, Decimal("0.00"))
        self.assertEqual(payload.budget_max, Decimal("0.00"))
        self.assertIsNone(payload.design_notes)

    def test_all_supported_room_types_accepted_and_invalid_rejected(self) -> None:
        for room_type in ROOM_TYPES:
            model = RoomCreate(name="Sample Room", room_type=room_type)
            self.assertEqual(model.room_type, room_type)

        for bad_type in ("study", "garage", "foyer", "", None):
            with self.assertRaises(ValidationError):
                RoomCreate(name="Room", room_type=bad_type)  # type: ignore[arg-type]

    def test_name_and_notes_length_blank_and_control_char_checks(self) -> None:
        for bad_name in ("", "   \t\n  ", "x" * 121, "Living\x00Room"):
            with self.assertRaises(ValidationError):
                RoomCreate(name=bad_name, room_type="living_room")

        for bad_notes in ("n" * 2001, "Note\x00with NUL"):
            with self.assertRaises(ValidationError):
                RoomCreate(name="Bedroom", room_type="bedroom", design_notes=bad_notes)

    def test_budget_rejects_negative_nan_inf_bool_overflow_excess_scale_and_inverted_range(
        self,
    ) -> None:
        bad_amounts: list[object] = [
            -1,
            "-0.01",
            float("nan"),
            float("inf"),
            float("-inf"),
            "NaN",
            "Infinity",
            "-Infinity",
            True,
            False,
            "100.123",
            "10000000000.00",
            "",
        ]
        for amount in bad_amounts:
            with self.assertRaises(ValidationError):
                RoomCreate(name="Kitchen", room_type="kitchen", budget_min=amount)  # type: ignore[arg-type]

        with self.assertRaises(ValidationError):
            RoomCreate(
                name="Dining",
                room_type="dining_room",
                budget_min=50000,
                budget_max=20000,
            )

    def test_currency_rejects_unsupported_and_null_values(self) -> None:
        for bad_currency in ("JPY", "XYZ", "inr", "", None):
            with self.assertRaises(ValidationError):
                RoomCreate(name="Balcony", room_type="balcony", currency=bad_currency)  # type: ignore[arg-type]

        with self.assertRaises(ValidationError):
            RoomUpdate(currency=None)

    def test_forbidden_system_fields_rejected_on_create_and_update(self) -> None:
        forbidden_cases = [
            {"id": "11111111-1111-4111-8111-111111111111"},
            {"project_id": "11111111-1111-4111-8111-111111111111"},
            {"user_id": USER_A_ID},
            {"original_image_path": "rooms/secret.jpg"},
            {"created_at": "2026-12-01T00:00:00Z"},
            {"updated_at": "2026-12-01T00:00:00Z"},
            {"unknown": "field"},
        ]
        for extra in forbidden_cases:
            with self.assertRaises(ValidationError):
                RoomCreate.model_validate(
                    {"name": "Bathroom", "room_type": "bathroom", **extra}
                )
            with self.assertRaises(ValidationError):
                RoomUpdate.model_validate({"name": "Updated Bathroom", **extra})

    def test_room_update_enforces_non_empty_non_null_required_and_inline_budget_range(
        self,
    ) -> None:
        with self.assertRaises(ValidationError):
            RoomUpdate.model_validate({})
        with self.assertRaises(ValidationError):
            RoomUpdate(name=None)
        with self.assertRaises(ValidationError):
            RoomUpdate(room_type=None)
        with self.assertRaises(ValidationError):
            RoomUpdate(budget_min=50000, budget_max=40000)

        clear_update = RoomUpdate.model_validate(
            {
                "preferred_style_id": None,
                "budget_min": None,
                "budget_max": None,
                "design_notes": None,
            }
        )
        self.assertEqual(
            clear_update.model_fields_set,
            {"preferred_style_id", "budget_min", "budget_max", "design_notes"},
        )
        self.assertIsNone(clear_update.design_notes)


class RoomRouteInputValidationTests(unittest.TestCase):
    """Verifies FastAPI path/query parameter validation and safe error envelopes."""

    def setUp(self) -> None:
        self.keypair = EphemeralEcKeypair("room-val-kid")
        self.backend = MockRoomsSupabaseBackend(self.keypair)
        self.token_a = self.keypair.issue_token(sub=USER_A_ID)
        self.project = self.backend.seed_project(user_id=USER_A_ID, title="Validation Project")
        self.room = self.backend.seed_room(project_id=self.project["id"], name="Study")
        self.settings = get_settings(
            env_file=None,
            app_env="testing",
            supabase_url=TEST_SUPABASE_URL,
            supabase_publishable_key=TEST_PUBLISHABLE_KEY,
        )
        self.app = create_application(self.settings)
        self.mock_http = make_jwks_async_client(self.backend.handle_request)
        asyncio.run(self.app.state.supabase_http_client.aclose())
        self.app.state.supabase_http_client = self.mock_http
        self.app.state.jwt_verifier = SupabaseJwtVerifier(self.settings, http_client=self.mock_http)

    def tearDown(self) -> None:
        asyncio.run(self.mock_http.aclose())

    def test_invalid_uuids_and_query_params_return_422_without_reflecting_inputs(self) -> None:
        headers = [("Authorization", f"Bearer {self.token_a}")]

        status_bad_proj, _, raw_proj = asyncio.run(
            invoke_asgi(
                self.app,
                "GET",
                "/api/v1/projects/not-a-uuid/rooms",
                headers=headers,
            )
        )
        self.assertEqual(status_bad_proj, 422)
        self.assertNotIn("not-a-uuid", raw_proj.decode("utf-8"))

        status_bad_room, _, raw_room = asyncio.run(
            invoke_asgi(
                self.app,
                "GET",
                f"/api/v1/projects/{self.project['id']}/rooms/bad-room-id",
                headers=headers,
            )
        )
        self.assertEqual(status_bad_room, 422)
        self.assertNotIn("bad-room-id", raw_room.decode("utf-8"))

        for bad_query in (
            "room_type=penthouse",
            "page=0",
            "limit=101",
            "sort_by=budget_min",
            "sort_order=random",
        ):
            status_code, _, raw = asyncio.run(
                invoke_asgi(
                    self.app,
                    "GET",
                    f"/api/v1/projects/{self.project['id']}/rooms",
                    headers=headers,
                    query_string=bad_query,
                )
            )
            self.assertEqual(status_code, 422, msg=f"Expected 422 for {bad_query}")
            envelope = json.loads(raw.decode("utf-8"))["error"]
            self.assertEqual(envelope["code"], "validation_error")
