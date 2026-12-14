"""Tests for request correlation IDs and sanitized JSON error responses."""

import asyncio
import io
import json
import logging
import unittest
import uuid

from pydantic import BaseModel

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.main import create_application
from tests.asgi_helpers import invoke_asgi


class _TestPayload(BaseModel):
    count: int
    secret_note: str


class ErrorHandlingAndRequestIdTests(unittest.TestCase):
    """Covers 404, 405, 422, unhandled 500 sanitization, CORS on errors, and X-Request-ID."""

    def setUp(self) -> None:
        self.settings = get_settings(
            env_file=None,
            app_env="production",
            cors_allowed_origins=("https://app.ruumivo.example",),
        )
        self.app = create_application(self.settings)

    def tearDown(self) -> None:
        configure_logging(level=logging.INFO, app_env="testing")

    def test_not_found_and_method_not_allowed_use_standard_error_envelope(self) -> None:
        status_404, headers_404, body_404 = asyncio.run(
            invoke_asgi(self.app, "GET", "/api/v1/nonexistent")
        )
        self.assertEqual(status_404, 404)
        payload_404 = json.loads(body_404.decode("utf-8"))
        self.assertEqual(payload_404["error"]["code"], "not_found")
        self.assertEqual(payload_404["error"]["request_id"], headers_404.get("x-request-id"))

        status_405, headers_405, body_405 = asyncio.run(
            invoke_asgi(self.app, "POST", "/api/v1/health")
        )
        self.assertEqual(status_405, 405)
        self.assertIn("GET", headers_405.get("allow", ""))
        payload_405 = json.loads(body_405.decode("utf-8"))
        self.assertEqual(payload_405["error"]["code"], "method_not_allowed")
        self.assertEqual(payload_405["error"]["request_id"], headers_405.get("x-request-id"))

    def test_request_ids_are_unique_uuid4_and_ignore_untrusted_client_header(self) -> None:
        malicious_id = "forged-id\r\nFAKE=1"
        _, h1, _ = asyncio.run(
            invoke_asgi(
                self.app,
                "GET",
                "/api/v1/health",
                headers=[("X-Request-ID", malicious_id)],
            )
        )
        _, h2, _ = asyncio.run(invoke_asgi(self.app, "GET", "/api/v1/health"))

        id1 = h1.get("x-request-id", "")
        id2 = h2.get("x-request-id", "")
        self.assertNotEqual(id1, malicious_id)
        self.assertNotEqual(id1, id2)
        self.assertEqual(uuid.UUID(id1).version, 4)
        self.assertEqual(uuid.UUID(id2).version, 4)

    def test_validation_error_omits_raw_input_values_and_secrets(self) -> None:
        # Attach an ephemeral validation route strictly on an isolated test app instance.
        @self.app.post("/_test/validate")
        async def _validate(payload: _TestPayload) -> dict[str, int]:
            return {"count": payload.count}

        secret_value = "my-sensitive-api-token-999"
        body = json.dumps({"count": "not-an-int", "secret_note": secret_value}).encode("utf-8")
        status_code, headers, raw_body = asyncio.run(
            invoke_asgi(
                self.app,
                "POST",
                "/_test/validate",
                headers=[("Content-Type", "application/json")],
                body=body,
            )
        )

        self.assertEqual(status_code, 422)
        text_body = raw_body.decode("utf-8")
        self.assertNotIn(secret_value, text_body)
        self.assertNotIn("not-an-int", text_body)

        parsed = json.loads(text_body)
        self.assertEqual(parsed["error"]["code"], "validation_error")
        self.assertEqual(parsed["error"]["request_id"], headers.get("x-request-id"))
        self.assertEqual(parsed["error"]["details"][0]["field"], "body.count")

    def test_unhandled_500_sanitizes_response_preserves_cors_and_correlates_logs(self) -> None:
        log_stream = io.StringIO()
        configure_logging(level=logging.INFO, app_env="production", stream=log_stream)

        @self.app.get("/_test/explode")
        async def _explode() -> dict[str, str]:
            raise RuntimeError("postgresql://db_user:SUPER_SECRET_PASSWORD@db/internal")

        status_code, headers, raw_body = asyncio.run(
            invoke_asgi(
                self.app,
                "GET",
                "/_test/explode",
                headers=[
                    ("Origin", "https://app.ruumivo.example"),
                    ("Authorization", "Bearer top-secret-jwt-value"),
                    ("Cookie", "session=top-secret-cookie"),
                ],
                raise_server_exceptions=False,
            )
        )

        self.assertEqual(status_code, 500)
        response_text = raw_body.decode("utf-8")
        self.assertNotIn("Traceback", response_text)
        self.assertNotIn("SUPER_SECRET_PASSWORD", response_text)
        self.assertNotIn("postgresql://", response_text)
        self.assertNotIn("RuntimeError", response_text)

        payload = json.loads(response_text)
        request_id = headers.get("x-request-id")
        self.assertIsNotNone(request_id)
        self.assertEqual(
            payload,
            {
                "error": {
                    "code": "internal_server_error",
                    "message": "An unexpected internal error occurred.",
                    "request_id": request_id,
                }
            },
        )
        self.assertEqual(headers.get("access-control-allow-origin"), "https://app.ruumivo.example")

        log_output = log_stream.getvalue()
        self.assertNotIn("SUPER_SECRET_PASSWORD", log_output)
        self.assertNotIn("top-secret-jwt-value", log_output)
        self.assertNotIn("top-secret-cookie", log_output)
        logged_record = json.loads(log_output.strip().splitlines()[-1])
        self.assertEqual(logged_record["request_id"], request_id)
        self.assertEqual(logged_record["level"], "ERROR")


if __name__ == "__main__":
    unittest.main()
