"""Endpoint tests for GET /api/v1/auth/me, error contracts, OpenAPI, and secret hygiene."""

import asyncio
import io
import json
import logging
import unittest

import httpx

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.core.security import SupabaseJwtVerifier
from app.main import create_application
from tests.asgi_helpers import invoke_asgi
from tests.jwt_fixtures import (
    TEST_PUBLISHABLE_KEY,
    TEST_SUPABASE_URL,
    USER_A_ID,
    EphemeralEcKeypair,
    make_jwks_async_client,
)


class AuthEndpointTests(unittest.TestCase):
    """Covers /api/v1/auth/me, unconfigured readiness isolation, OpenAPI security, and logs."""

    def setUp(self) -> None:
        self.keypair = EphemeralEcKeypair("auth-kid-1")
        self.settings = get_settings(
            env_file=None,
            app_env="testing",
            supabase_url=TEST_SUPABASE_URL,
            supabase_publishable_key=TEST_PUBLISHABLE_KEY,
        )
        self.app = create_application(self.settings)

        async def jwks_handler(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={"keys": [self.keypair.to_jwk()]})

        self.mock_http = make_jwks_async_client(jwks_handler)
        asyncio.run(self.app.state.supabase_http_client.aclose())
        self.app.state.supabase_http_client = self.mock_http
        self.app.state.jwt_verifier = SupabaseJwtVerifier(
            self.settings,
            http_client=self.mock_http,
        )

    def tearDown(self) -> None:
        asyncio.run(self.mock_http.aclose())
        configure_logging(level=logging.INFO, app_env="testing")

    def test_auth_me_returns_verified_identity_and_no_store_cache_headers(self) -> None:
        token = self.keypair.issue_token(
            sub=USER_A_ID,
            extra_claims={"email": "private-user@example.com"},
        )
        status_code, headers, raw_body = asyncio.run(
            invoke_asgi(
                self.app,
                "GET",
                "/api/v1/auth/me",
                headers=[("Authorization", f"Bearer {token}")],
            )
        )

        self.assertEqual(status_code, 200)
        self.assertEqual(headers.get("cache-control"), "private, no-store")
        self.assertEqual(headers.get("pragma"), "no-cache")
        self.assertIsNotNone(headers.get("x-request-id"))

        payload = json.loads(raw_body.decode("utf-8"))
        self.assertEqual(payload, {"user_id": USER_A_ID, "role": "authenticated"})
        self.assertNotIn("email", payload)

    def test_rejects_missing_non_bearer_query_token_and_expired_credentials(self) -> None:
        token = self.keypair.issue_token()
        expired = self.keypair.issue_token(exp_offset=-30, iat_offset=-60)

        cases: list[tuple[str, list[tuple[str, str]], str, str]] = [
            ("/api/v1/auth/me", [], "", "auth_required"),
            ("/api/v1/auth/me", [("Authorization", f"Basic {token}")], "", "auth_required"),
            ("/api/v1/auth/me", [("X-User-Id", USER_A_ID)], "", "auth_required"),
            ("/api/v1/auth/me", [], f"access_token={token}&token={token}", "auth_required"),
            ("/api/v1/auth/me", [("Authorization", f"Bearer {expired}")], "", "access_token_expired"),
            ("/api/v1/auth/me", [("Authorization", "Bearer bad.jwt.value")], "", "invalid_access_token"),
        ]

        for path, req_headers, qs, expected_code in cases:
            with self.subTest(expected_code=expected_code, qs=qs, req_headers=req_headers):
                status_code, resp_headers, raw_body = asyncio.run(
                    invoke_asgi(self.app, "GET", path, headers=req_headers, query_string=qs)
                )
                self.assertEqual(status_code, 401)
                self.assertEqual(resp_headers.get("www-authenticate"), "Bearer")
                self.assertEqual(resp_headers.get("cache-control"), "private, no-store")
                body = json.loads(raw_body.decode("utf-8"))
                self.assertEqual(body["error"]["code"], expected_code)
                self.assertEqual(body["error"]["request_id"], resp_headers.get("x-request-id"))

    def test_auth_failure_logs_and_responses_never_leak_tokens_or_keys(self) -> None:
        log_stream = io.StringIO()
        configure_logging(level=logging.INFO, app_env="production", stream=log_stream)
        bad_token = self.keypair.issue_token(iss="https://wrong-issuer.example/auth/v1")

        status_code, _, raw_body = asyncio.run(
            invoke_asgi(
                self.app,
                "GET",
                "/api/v1/auth/me",
                headers=[("Authorization", f"Bearer {bad_token}")],
            )
        )
        self.assertEqual(status_code, 401)
        response_text = raw_body.decode("utf-8")
        log_text = log_stream.getvalue()
        for sensitive in (bad_token, TEST_PUBLISHABLE_KEY, "wrong-issuer.example"):
            self.assertNotIn(sensitive, response_text)
            self.assertNotIn(sensitive, log_text)

    def test_unconfigured_supabase_keeps_health_200_and_fails_auth_503(self) -> None:
        unconfigured_app = create_application(get_settings(env_file=None, app_env="testing"))
        try:
            health_status, _, _ = asyncio.run(
                invoke_asgi(unconfigured_app, "GET", "/api/v1/health")
            )
            self.assertEqual(health_status, 200)

            tok = self.keypair.issue_token()
            auth_status, _, auth_body = asyncio.run(
                invoke_asgi(
                    unconfigured_app,
                    "GET",
                    "/api/v1/auth/me",
                    headers=[("Authorization", f"Bearer {tok}")],
                )
            )
            self.assertEqual(auth_status, 503)
            self.assertEqual(
                json.loads(auth_body.decode("utf-8"))["error"]["code"],
                "auth_service_unavailable",
            )
        finally:
            asyncio.run(unconfigured_app.state.supabase_http_client.aclose())

    def test_openapi_documents_bearer_security_on_protected_routes_only(self) -> None:
        schema = self.app.openapi()
        schemes = schema["components"]["securitySchemes"]
        self.assertIn("SupabaseBearerAuth", schemes)
        self.assertEqual(schemes["SupabaseBearerAuth"]["type"], "http")
        self.assertEqual(schemes["SupabaseBearerAuth"]["scheme"], "bearer")

        auth_op = schema["paths"]["/api/v1/auth/me"]["get"]
        self.assertEqual(auth_op["security"], [{"SupabaseBearerAuth": []}])

        health_op = schema["paths"]["/api/v1/health"]["get"]
        self.assertNotIn("security", health_op)


if __name__ == "__main__":
    unittest.main()
