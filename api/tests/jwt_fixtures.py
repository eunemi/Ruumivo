"""Test-only ephemeral cryptographic fixtures and JWKS mock helpers."""

import json
import time
from typing import Any

from cryptography.hazmat.primitives.asymmetric import ec
import httpx
import jwt
from jwt.algorithms import ECAlgorithm

TEST_SUPABASE_URL = "https://example-project.supabase.co"
TEST_SUPABASE_ISSUER = f"{TEST_SUPABASE_URL}/auth/v1"
TEST_SUPABASE_JWKS_URL = f"{TEST_SUPABASE_ISSUER}/.well-known/jwks.json"
TEST_PUBLISHABLE_KEY = "sb_publishable_test_public_key_value"

USER_A_ID = "11111111-1111-4111-8111-111111111111"
USER_B_ID = "22222222-2222-4222-8222-222222222222"
SESSION_A_ID = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
SESSION_B_ID = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"


class EphemeralEcKeypair:
    """In-memory ES256 test signing keypair never persisted or reused in production."""

    def __init__(self, kid: str) -> None:
        self.kid = kid
        self.private_key = ec.generate_private_key(ec.SECP256R1())
        self.public_key = self.private_key.public_key()

    def to_jwk(self) -> dict[str, Any]:
        jwk = json.loads(ECAlgorithm.to_jwk(self.public_key))
        jwk.update({"kid": self.kid, "use": "sig", "alg": "ES256"})
        return jwk

    def issue_token(
        self,
        *,
        sub: str = USER_A_ID,
        role: str = "authenticated",
        aud: str = "authenticated",
        iss: str = TEST_SUPABASE_ISSUER,
        exp_offset: int = 300,
        iat_offset: int = -10,
        nbf_offset: int | None = None,
        session_id: str | None = SESSION_A_ID,
        extra_claims: dict[str, Any] | None = None,
        headers_override: dict[str, Any] | None = None,
        omit_claims: tuple[str, ...] = (),
        omit_kid: bool = False,
    ) -> str:
        now = int(time.time())
        payload: dict[str, Any] = {
            "sub": sub,
            "role": role,
            "aud": aud,
            "iss": iss,
            "exp": now + exp_offset,
            "iat": now + iat_offset,
        }
        if nbf_offset is not None:
            payload["nbf"] = now + nbf_offset
        if session_id is not None:
            payload["session_id"] = session_id
        if extra_claims:
            payload.update(extra_claims)
        for claim in omit_claims:
            payload.pop(claim, None)

        headers: dict[str, Any] = {}
        if not omit_kid:
            headers["kid"] = self.kid
        if headers_override:
            headers.update(headers_override)

        return jwt.encode(
            payload,
            self.private_key,
            algorithm="ES256",
            headers=headers,
        )


def build_legacy_hs256_token(
    *,
    secret: str = "test-only-ephemeral-hmac-key-at-least-32-bytes-long",
    sub: str = USER_A_ID,
    role: str = "authenticated",
    aud: str = "authenticated",
    iss: str = TEST_SUPABASE_ISSUER,
    exp_offset: int = 300,
) -> str:
    """Generates an isolated HS256 test JWT for verifying legacy Auth-server fallback."""
    now = int(time.time())
    payload = {
        "sub": sub,
        "role": role,
        "aud": aud,
        "iss": iss,
        "exp": now + exp_offset,
        "iat": now - 10,
    }
    return jwt.encode(payload, secret, algorithm="HS256")


class ManualClock:
    """Deterministic monotonic clock helper for JWKS TTL & cooldown tests."""

    def __init__(self, initial: float = 1000.0) -> None:
        self.now = initial

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> float:
        self.now += seconds
        return self.now


def make_jwks_async_client(
    handler: Any,
) -> httpx.AsyncClient:
    """Creates a clean httpx.AsyncClient backed strictly by an isolated MockTransport."""
    return httpx.AsyncClient(
        transport=httpx.MockTransport(handler),
        timeout=httpx.Timeout(5.0),
        follow_redirects=False,
    )
