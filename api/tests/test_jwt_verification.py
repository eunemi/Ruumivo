"""Tests for cryptographic JWT verification, JWKS caching/rotation, and failure handling."""

import asyncio
import base64
import json
import time
import unittest
from uuid import UUID

import httpx
import jwt

from app.core.config import get_settings
from app.core.errors import (
    AuthenticationError,
    AuthorizationForbiddenError,
    AuthServiceUnavailableError,
)
from app.core.security import SupabaseJwtVerifier
from tests.jwt_fixtures import (
    TEST_PUBLISHABLE_KEY,
    TEST_SUPABASE_ISSUER,
    TEST_SUPABASE_URL,
    USER_A_ID,
    EphemeralEcKeypair,
    ManualClock,
    build_legacy_hs256_token,
    make_jwks_async_client,
)


def _unsigned_token(payload: dict[str, object]) -> str:
    header_b64 = base64.urlsafe_b64encode(
        json.dumps({"alg": "none", "typ": "JWT"}).encode("utf-8")
    ).rstrip(b"=").decode("ascii")
    payload_b64 = base64.urlsafe_b64encode(
        json.dumps(payload).encode("utf-8")
    ).rstrip(b"=").decode("ascii")
    return f"{header_b64}.{payload_b64}.fake"


class JwtVerificationTests(unittest.TestCase):
    """Covers asymmetric JWKS validation, claim enforcement, caching, throttling, and HS256 fallback."""

    def setUp(self) -> None:
        self.primary_key = EphemeralEcKeypair("kid-primary")
        self.rotated_key = EphemeralEcKeypair("kid-rotated")
        self.attacker_key = EphemeralEcKeypair("kid-primary")
        self.settings = get_settings(
            env_file=None,
            app_env="testing",
            supabase_url=TEST_SUPABASE_URL,
            supabase_publishable_key=TEST_PUBLISHABLE_KEY,
            supabase_jwt_clock_skew_seconds=2,
            supabase_jwks_cache_ttl_seconds=300,
            supabase_jwks_refresh_cooldown_seconds=60,
        )

    def _verifier_with_keys(
        self,
        keys_provider,
        *,
        clock: ManualClock | None = None,
        allow_hs256: bool = False,
    ) -> tuple[SupabaseJwtVerifier, httpx.AsyncClient, dict[str, int]]:
        calls = {"jwks": 0, "user": 0}

        async def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/.well-known/jwks.json"):
                calls["jwks"] += 1
                result = keys_provider(calls["jwks"], request)
                if isinstance(result, httpx.Response):
                    return result
                return httpx.Response(200, json=result)
            if request.url.path.endswith("/auth/v1/user"):
                calls["user"] += 1
                result = keys_provider(calls["user"], request)
                if isinstance(result, httpx.Response):
                    return result
                return httpx.Response(200, json=result)
            return httpx.Response(404, json={"error": "unexpected_path"})

        settings = get_settings(
            env_file=None,
            app_env="testing",
            supabase_url=TEST_SUPABASE_URL,
            supabase_publishable_key=TEST_PUBLISHABLE_KEY,
            supabase_allow_legacy_hs256=allow_hs256,
            supabase_jwt_clock_skew_seconds=2,
            supabase_jwks_cache_ttl_seconds=300,
            supabase_jwks_refresh_cooldown_seconds=60,
        )
        http_client = make_jwks_async_client(handler)
        verifier = SupabaseJwtVerifier(settings, http_client=http_client, clock=clock)
        return verifier, http_client, calls

    def test_valid_es256_token_verifies_and_caches_jwks_across_requests(self) -> None:
        clock = ManualClock()
        verifier, http_client, calls = self._verifier_with_keys(
            lambda _n, _r: {"keys": [self.primary_key.to_jwk()]},
            clock=clock,
        )
        token = self.primary_key.issue_token()

        try:
            u1 = asyncio.run(verifier.verify_access_token(token))
            clock.advance(30)
            u2 = asyncio.run(verifier.verify_access_token(token))
        finally:
            asyncio.run(http_client.aclose())

        self.assertEqual(u1.user_id, UUID(USER_A_ID))
        self.assertEqual(u1.role, "authenticated")
        self.assertEqual(u1, u2)
        self.assertEqual(calls["jwks"], 1)

    def test_jwks_handles_legitimate_key_rotation_and_throttles_unknown_kid_floods(self) -> None:
        clock = ManualClock()
        active_jwks = {"keys": [self.primary_key.to_jwk()]}
        verifier, http_client, calls = self._verifier_with_keys(
            lambda _n, _r: active_jwks,
            clock=clock,
        )

        try:
            # 1. Warm cache with primary key
            asyncio.run(verifier.verify_access_token(self.primary_key.issue_token()))
            self.assertEqual(calls["jwks"], 1)

            # 2. Rotate key on Supabase and present token signed by kid-rotated -> triggers 1 refresh
            active_jwks = {"keys": [self.primary_key.to_jwk(), self.rotated_key.to_jwk()]}
            rotated_user = asyncio.run(
                verifier.verify_access_token(self.rotated_key.issue_token())
            )
            self.assertEqual(rotated_user.user_id, UUID(USER_A_ID))
            self.assertEqual(calls["jwks"], 2)

            # 3. Unknown kid floods trigger at most 1 JWKS fetch inside cooldown window
            unknown_key = EphemeralEcKeypair("unknown-kid-1")
            for idx in range(5):
                with self.assertRaises(AuthenticationError) as ctx:
                    asyncio.run(
                        verifier.verify_access_token(
                            unknown_key.issue_token(headers_override={"kid": f"bad-{idx}"})
                        )
                    )
                self.assertEqual(ctx.exception.code, "invalid_access_token")
            self.assertEqual(calls["jwks"], 3)

            # 4. After cooldown passes, another unknown kid is allowed to refresh once
            clock.advance(61)
            with self.assertRaises(AuthenticationError):
                asyncio.run(verifier.verify_access_token(unknown_key.issue_token()))
            self.assertEqual(calls["jwks"], 4)
        finally:
            asyncio.run(http_client.aclose())

    def test_jwks_network_errors_and_malformed_payload_fail_closed_with_503(self) -> None:
        async def failing_handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectTimeout("timeout", request=request)

        client = make_jwks_async_client(failing_handler)
        verifier = SupabaseJwtVerifier(self.settings, http_client=client)
        try:
            with self.assertRaises(AuthServiceUnavailableError):
                asyncio.run(verifier.verify_access_token(self.primary_key.issue_token()))
        finally:
            asyncio.run(client.aclose())

        verifier2, client2, _ = self._verifier_with_keys(lambda _n, _r: {"bad": "shape"})
        try:
            with self.assertRaises(AuthServiceUnavailableError):
                asyncio.run(verifier2.verify_access_token(self.primary_key.issue_token()))
        finally:
            asyncio.run(client2.aclose())

    def test_rejects_expired_wrong_sig_issuer_audience_role_claims_and_algorithms(self) -> None:
        verifier, http_client, calls = self._verifier_with_keys(
            lambda _n, _r: {"keys": [self.primary_key.to_jwk()]},
        )
        now = int(time.time())

        token_cases: list[tuple[str, str, type[Exception], str]] = [
            ("malformed", "not.a.jwt", AuthenticationError, "invalid_access_token"),
            ("publishable_key", TEST_PUBLISHABLE_KEY, AuthenticationError, "invalid_access_token"),
            (
                "alg_none",
                _unsigned_token(
                    {
                        "sub": USER_A_ID,
                        "role": "authenticated",
                        "aud": "authenticated",
                        "iss": TEST_SUPABASE_ISSUER,
                        "exp": now + 300,
                        "iat": now,
                    }
                ),
                AuthenticationError,
                "invalid_access_token",
            ),
            (
                "hs256_disabled",
                build_legacy_hs256_token(),
                AuthenticationError,
                "invalid_access_token",
            ),
            (
                "jku_forbidden_header",
                self.primary_key.issue_token(
                    headers_override={"jku": "https://evil.example/jwks.json"}
                ),
                AuthenticationError,
                "invalid_access_token",
            ),
            (
                "missing_kid",
                self.primary_key.issue_token(omit_kid=True),
                AuthenticationError,
                "invalid_access_token",
            ),
            (
                "wrong_signature",
                self.attacker_key.issue_token(),
                AuthenticationError,
                "invalid_access_token",
            ),
            (
                "expired",
                self.primary_key.issue_token(exp_offset=-30, iat_offset=-60),
                AuthenticationError,
                "access_token_expired",
            ),
            (
                "future_nbf",
                self.primary_key.issue_token(nbf_offset=120),
                AuthenticationError,
                "invalid_access_token",
            ),
            (
                "future_iat",
                self.primary_key.issue_token(iat_offset=120),
                AuthenticationError,
                "invalid_access_token",
            ),
            (
                "wrong_issuer",
                self.primary_key.issue_token(iss="https://other.supabase.co/auth/v1"),
                AuthenticationError,
                "invalid_access_token",
            ),
            (
                "wrong_audience",
                self.primary_key.issue_token(aud="service_role"),
                AuthenticationError,
                "invalid_access_token",
            ),
            (
                "missing_sub",
                self.primary_key.issue_token(omit_claims=("sub",)),
                AuthenticationError,
                "invalid_access_token",
            ),
            (
                "invalid_sub_uuid",
                self.primary_key.issue_token(sub="not-a-valid-uuid"),
                AuthenticationError,
                "invalid_access_token",
            ),
            (
                "anon_role",
                self.primary_key.issue_token(role="anon"),
                AuthenticationError,
                "invalid_access_token",
            ),
            (
                "service_role",
                self.primary_key.issue_token(role="service_role"),
                AuthenticationError,
                "invalid_access_token",
            ),
            (
                "anonymous_session",
                self.primary_key.issue_token(extra_claims={"is_anonymous": True}),
                AuthenticationError,
                "invalid_access_token",
            ),
            (
                "unexpected_verified_role",
                self.primary_key.issue_token(role="restricted_guest"),
                AuthorizationForbiddenError,
                "access_forbidden",
            ),
        ]

        try:
            for name, tok, expected_exc, expected_code in token_cases:
                with self.subTest(case=name), self.assertRaises(expected_exc) as ctx:
                    asyncio.run(verifier.verify_access_token(tok))
                self.assertEqual(ctx.exception.code, expected_code)
            self.assertEqual(calls["user"], 0)
        finally:
            asyncio.run(http_client.aclose())

    def test_legacy_hs256_fallback_verifies_via_auth_server_and_blocks_anon_locally(self) -> None:
        def auth_handler(_n: int, request: httpx.Request) -> httpx.Response:
            auth_header = request.headers.get("authorization", "")
            if auth_header == f"Bearer {valid_hs256}":
                return httpx.Response(
                    200,
                    json={
                        "id": USER_A_ID,
                        "aud": "authenticated",
                        "role": "authenticated",
                        "app_metadata": {},
                        "user_metadata": {},
                        "created_at": "2026-12-10T00:00:00Z",
                        "is_anonymous": False,
                    },
                )
            return httpx.Response(401, json={"error": "invalid_token"})

        valid_hs256 = build_legacy_hs256_token(sub=USER_A_ID, role="authenticated")
        anon_hs256 = build_legacy_hs256_token(sub=USER_A_ID, role="anon")

        verifier, http_client, calls = self._verifier_with_keys(auth_handler, allow_hs256=True)
        try:
            # Anon HS256 rejected locally with 0 HTTP calls to Auth server
            with self.assertRaises(AuthenticationError):
                asyncio.run(verifier.verify_access_token(anon_hs256))
            self.assertEqual(calls["user"], 0)

            # Valid HS256 user token delegates verification cleanly to Auth server
            user = asyncio.run(verifier.verify_access_token(valid_hs256))
            self.assertEqual(user.user_id, UUID(USER_A_ID))
            self.assertEqual(user.role, "authenticated")
            self.assertEqual(calls["user"], 1)
        finally:
            asyncio.run(http_client.aclose())


if __name__ == "__main__":
    unittest.main()
