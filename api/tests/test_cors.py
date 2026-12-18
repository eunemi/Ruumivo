"""Tests for strict CORS origin allowlisting, preflight handling, and rejection."""

import asyncio
import unittest

from app.core.config import get_settings
from app.main import create_application
from tests.asgi_helpers import invoke_asgi


class CorsPolicyTests(unittest.TestCase):
    """Ensures CORS only reflects explicitly allowed origins without wildcards or credentials."""

    def setUp(self) -> None:
        self.settings = get_settings(
            env_file=None,
            app_env="testing",
            cors_allowed_origins=("http://localhost:3000", "https://app.ruumivo.example"),
        )
        self.app = create_application(self.settings)

    def test_allowed_origin_receives_exact_cors_headers_without_wildcard_or_credentials(self) -> None:
        status_code, headers, _ = asyncio.run(
            invoke_asgi(
                self.app,
                "GET",
                "/api/v1/health",
                headers=[("Origin", "http://localhost:3000")],
            )
        )
        self.assertEqual(status_code, 200)
        self.assertEqual(headers.get("access-control-allow-origin"), "http://localhost:3000")
        self.assertNotIn("access-control-allow-credentials", headers)
        self.assertEqual(headers.get("access-control-expose-headers"), "X-Request-ID, Retry-After")

    def test_disallowed_origin_receives_no_allow_origin_header(self) -> None:
        status_code, headers, _ = asyncio.run(
            invoke_asgi(
                self.app,
                "GET",
                "/api/v1/health",
                headers=[("Origin", "https://untrusted.example")],
            )
        )
        self.assertEqual(status_code, 200)
        self.assertNotIn("access-control-allow-origin", headers)
        self.assertEqual(headers.get("vary"), "Origin")

    def test_preflight_allows_configured_origin_and_headers(self) -> None:
        status_code, headers, _ = asyncio.run(
            invoke_asgi(
                self.app,
                "OPTIONS",
                "/api/v1/health",
                headers=[
                    ("Origin", "https://app.ruumivo.example"),
                    ("Access-Control-Request-Method", "GET"),
                    ("Access-Control-Request-Headers", "Authorization, Content-Type"),
                ],
            )
        )
        self.assertEqual(status_code, 200)
        self.assertEqual(headers.get("access-control-allow-origin"), "https://app.ruumivo.example")
        self.assertIsNotNone(headers.get("x-request-id"))

    def test_preflight_blocks_disallowed_origin(self) -> None:
        status_code, headers, _ = asyncio.run(
            invoke_asgi(
                self.app,
                "OPTIONS",
                "/api/v1/health",
                headers=[
                    ("Origin", "https://evil.example"),
                    ("Access-Control-Request-Method", "GET"),
                ],
            )
        )
        self.assertEqual(status_code, 400)
        self.assertNotIn("access-control-allow-origin", headers)

    def test_empty_cors_origins_rejects_cross_origin_requests(self) -> None:
        locked_app = create_application(
            get_settings(env_file=None, app_env="testing", cors_allowed_origins=())
        )
        status_code, headers, _ = asyncio.run(
            invoke_asgi(
                locked_app,
                "GET",
                "/api/v1/health",
                headers=[("Origin", "http://localhost:3000")],
            )
        )
        self.assertEqual(status_code, 200)
        self.assertNotIn("access-control-allow-origin", headers)


if __name__ == "__main__":
    unittest.main()
