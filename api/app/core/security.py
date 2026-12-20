"""Supabase JWT cryptographic verification, JWKS caching, and Auth-server fallback."""

import asyncio
from collections.abc import Callable
import time
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID

import httpx
import jwt
from jwt.exceptions import (
    ExpiredSignatureError,
    InvalidAlgorithmError,
    InvalidAudienceError,
    InvalidIssuerError,
    ImmatureSignatureError,
    MissingRequiredClaimError,
    PyJWTError,
)
from supabase_auth.errors import AuthApiError, AuthError, AuthRetryableError

from app.core.config import Settings
from app.core.errors import (
    AuthenticationError,
    AuthorizationForbiddenError,
    AuthServiceUnavailableError,
)
from app.core.logging import get_logger
from app.integrations.supabase import create_anon_supabase_client
from app.schemas.auth import AuthenticatedUser

_logger = get_logger()

_MAX_JWT_LENGTH = 16384
_FORBIDDEN_HEADER_PARAMS = frozenset({"jku", "x5u", "jwk", "x5c", "crit"})
_PRIVILEGED_OR_ANON_ROLES = frozenset({"anon", "service_role", "supabase_admin"})
_ALLOWED_TOKEN_TYPES = frozenset({"jwt", "at+jwt"})


def _validate_jwt_shape(token: str) -> str:
    """Validates basic three-part JWT structure before parsing headers."""
    cleaned = token.strip()
    if not cleaned or len(cleaned) > _MAX_JWT_LENGTH or any(ch.isspace() for ch in cleaned):
        raise AuthenticationError(
            code="invalid_access_token",
            message="Malformed access token.",
        )
    parts = cleaned.split(".")
    if len(parts) != 3 or any(not segment for segment in parts):
        raise AuthenticationError(
            code="invalid_access_token",
            message="Malformed access token.",
        )
    return cleaned


def _extract_validated_header(token: str, settings: Settings) -> tuple[str, str | None]:
    """Extracts and strictly validates unverified JWT header parameters."""
    try:
        header = jwt.get_unverified_header(token)
    except PyJWTError as exc:
        raise AuthenticationError(
            code="invalid_access_token",
            message="Malformed access token.",
        ) from exc

    if not isinstance(header, dict):
        raise AuthenticationError(
            code="invalid_access_token",
            message="Malformed access token.",
        )

    if any(param in header for param in _FORBIDDEN_HEADER_PARAMS):
        raise AuthenticationError(
            code="invalid_access_token",
            message="Unsupported access token header parameters.",
        )

    typ = header.get("typ")
    if typ is not None and (not isinstance(typ, str) or typ.lower() not in _ALLOWED_TOKEN_TYPES):
        raise AuthenticationError(
            code="invalid_access_token",
            message="Unsupported access token type.",
        )

    alg = header.get("alg")
    if not isinstance(alg, str) or alg.lower() == "none":
        raise AuthenticationError(
            code="invalid_access_token",
            message="Unsupported token signing algorithm.",
        )

    allowed_algs = set(settings.supabase_jwt_algorithms)
    if settings.supabase_allow_legacy_hs256:
        allowed_algs.add("HS256")

    if alg not in allowed_algs:
        raise AuthenticationError(
            code="invalid_access_token",
            message="Unsupported token signing algorithm.",
        )

    kid = header.get("kid")
    if kid is not None and (not isinstance(kid, str) or not kid.strip()):
        raise AuthenticationError(
            code="invalid_access_token",
            message="Invalid access token key identifier.",
        )

    return alg, kid.strip() if isinstance(kid, str) else None


def _validate_verified_claims(payload: dict[str, Any]) -> AuthenticatedUser:
    """Enforces Supabase identity claims on an already cryptographically/Auth-verified payload."""
    if payload.get("is_anonymous") is True:
        raise AuthenticationError(
            code="invalid_access_token",
            message="Anonymous sessions are not permitted.",
        )

    raw_role = payload.get("role")
    if not isinstance(raw_role, str) or not raw_role.strip():
        raise AuthenticationError(
            code="invalid_access_token",
            message="Access token is missing a valid role claim.",
        )
    role = raw_role.strip()
    if role in _PRIVILEGED_OR_ANON_ROLES:
        raise AuthenticationError(
            code="invalid_access_token",
            message="API credentials cannot be used as a user access token.",
        )
    if role != "authenticated":
        raise AuthorizationForbiddenError(
            code="access_forbidden",
            message="Authenticated user role is required.",
        )

    raw_sub = payload.get("sub")
    if not isinstance(raw_sub, str) or not raw_sub.strip():
        raise AuthenticationError(
            code="invalid_access_token",
            message="Access token is missing a subject identifier.",
        )
    try:
        user_id = UUID(raw_sub.strip())
    except ValueError as exc:
        raise AuthenticationError(
            code="invalid_access_token",
            message="Access token contains an invalid user identifier.",
        ) from exc

    session_id: UUID | None = None
    raw_session_id = payload.get("session_id")
    if raw_session_id is not None:
        if not isinstance(raw_session_id, str) or not raw_session_id.strip():
            raise AuthenticationError(
                code="invalid_access_token",
                message="Access token contains an invalid session identifier.",
            )
        try:
            session_id = UUID(raw_session_id.strip())
        except ValueError as exc:
            raise AuthenticationError(
                code="invalid_access_token",
                message="Access token contains an invalid session identifier.",
            ) from exc

    raw_aal = payload.get("aal")
    aal = raw_aal.strip() if isinstance(raw_aal, str) and raw_aal.strip() in {"aal1", "aal2"} else None

    email_verified: bool | None = None
    if isinstance(payload.get("email_verified"), bool):
        email_verified = payload["email_verified"]
    elif payload.get("email_confirmed_at"):
        email_verified = True

    authenticated_at: int | None = None
    for ts_claim in ("auth_time", "iat"):
        raw_ts = payload.get(ts_claim)
        if isinstance(raw_ts, int) and not isinstance(raw_ts, bool) and raw_ts > 0:
            authenticated_at = raw_ts
            break

    return AuthenticatedUser(
        user_id=user_id,
        role=role,
        session_id=session_id,
        email_verified=email_verified,
        aal=aal,
        authenticated_at=authenticated_at,
    )


def _map_jwt_decode_error(exc: PyJWTError) -> AuthenticationError:
    """Translates PyJWT exceptions into sanitized client error codes without claim leakage."""
    if isinstance(exc, ExpiredSignatureError):
        return AuthenticationError(
            code="access_token_expired",
            message="Access token has expired.",
        )
    if isinstance(
        exc,
        (
            InvalidAlgorithmError,
            InvalidAudienceError,
            InvalidIssuerError,
            ImmatureSignatureError,
            MissingRequiredClaimError,
        ),
    ):
        return AuthenticationError(
            code="invalid_access_token",
            message="Invalid authentication credentials.",
        )
    return AuthenticationError(
        code="invalid_access_token",
        message="Invalid authentication credentials.",
    )


class SupabaseJwtVerifier:
    """Verifies Supabase JWTs using trusted JWKS caching or legacy Auth-server confirmation."""

    def __init__(
        self,
        settings: Settings,
        *,
        http_client: httpx.AsyncClient | None = None,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self._settings = settings
        self._http_client = http_client
        self._clock = clock or time.monotonic
        self._jwks_lock = asyncio.Lock()
        self._keys_by_kid: dict[str, dict[str, Any]] = {}
        self._jwks_fetched_at: float | None = None
        self._unknown_kid_cooldown_at: float | None = None

    def _trusted_jwks_url(self) -> str:
        jwks_url = self._settings.resolved_supabase_jwks_url
        issuer = self._settings.resolved_supabase_jwt_issuer
        if not self._settings.is_supabase_configured or not jwks_url or not issuer:
            raise AuthServiceUnavailableError(
                message="Supabase authentication is not configured on the backend."
            )
        parsed = urlsplit(jwks_url)
        issuer_parsed = urlsplit(issuer)
        if parsed.scheme != issuer_parsed.scheme or parsed.netloc != issuer_parsed.netloc:
            raise AuthServiceUnavailableError(
                message="Supabase JWKS endpoint failed trusted origin verification."
            )
        return jwks_url

    async def _fetch_jwks_from_trusted_endpoint(self) -> dict[str, dict[str, Any]]:
        jwks_url = self._trusted_jwks_url()
        client = self._http_client
        owns_client = client is None
        if client is None:
            client = httpx.AsyncClient(
                timeout=httpx.Timeout(self._settings.supabase_http_timeout_seconds),
                follow_redirects=False,
                http2=True,
            )

        try:
            response = await client.get(
                jwks_url,
                headers={"Accept": "application/json"},
            )
            response.raise_for_status()
            payload = response.json()
        except (httpx.TimeoutException, httpx.RequestError, httpx.HTTPStatusError, ValueError) as exc:
            _logger.error("Failed to retrieve Supabase JWKS (%s)", type(exc).__name__)
            raise AuthServiceUnavailableError(
                message="Unable to reach authentication signing keys."
            ) from exc
        finally:
            if owns_client:
                await client.aclose()

        raw_keys = payload.get("keys") if isinstance(payload, dict) else None
        if not isinstance(raw_keys, list):
            _logger.error("Malformed JWKS payload from Supabase Auth")
            raise AuthServiceUnavailableError(
                message="Authentication signing key response was invalid."
            )

        parsed_keys: dict[str, dict[str, Any]] = {}
        for entry in raw_keys:
            if not isinstance(entry, dict):
                continue
            entry_kid = entry.get("kid")
            entry_use = entry.get("use")
            if isinstance(entry_kid, str) and entry_kid.strip():
                if entry_use is not None and entry_use != "sig":
                    continue
                parsed_keys[entry_kid.strip()] = entry

        if not parsed_keys:
            _logger.error("Supabase JWKS response contained no usable signing keys")
            raise AuthServiceUnavailableError(
                message="No active authentication signing keys are available."
            )

        return parsed_keys

    async def _get_jwk_for_kid(self, kid: str) -> dict[str, Any]:
        now = self._clock()
        ttl = self._settings.supabase_jwks_cache_ttl_seconds
        cooldown = self._settings.supabase_jwks_refresh_cooldown_seconds

        if (
            self._jwks_fetched_at is not None
            and (now - self._jwks_fetched_at) < ttl
            and kid in self._keys_by_kid
        ):
            return self._keys_by_kid[kid]

        async with self._jwks_lock:
            now = self._clock()
            cache_fresh = (
                self._jwks_fetched_at is not None and (now - self._jwks_fetched_at) < ttl
            )
            if cache_fresh and kid in self._keys_by_kid:
                return self._keys_by_kid[kid]

            # Throttle external JWKS refreshes triggered by unknown kids during cache TTL.
            if (
                cache_fresh
                and self._unknown_kid_cooldown_at is not None
                and (now - self._unknown_kid_cooldown_at) < cooldown
            ):
                raise AuthenticationError(
                    code="invalid_access_token",
                    message="Unknown access token signing key.",
                )

            refreshed_keys = await self._fetch_jwks_from_trusted_endpoint()
            self._keys_by_kid = refreshed_keys
            self._jwks_fetched_at = self._clock()

            if kid in self._keys_by_kid:
                self._unknown_kid_cooldown_at = None
                return self._keys_by_kid[kid]

            self._unknown_kid_cooldown_at = self._jwks_fetched_at
            raise AuthenticationError(
                code="invalid_access_token",
                message="Unknown access token signing key.",
            )

    async def _verify_asymmetric_jwt(self, token: str, kid: str | None) -> dict[str, Any]:
        if not kid:
            raise AuthenticationError(
                code="invalid_access_token",
                message="Access token is missing a signing key identifier.",
            )
        expected_issuer = self._settings.resolved_supabase_jwt_issuer
        if not expected_issuer:
            raise AuthServiceUnavailableError(
                message="Supabase authentication is not configured on the backend."
            )

        jwk_dict = await self._get_jwk_for_kid(kid)
        try:
            jwk_key = jwt.PyJWK.from_dict(jwk_dict)
            payload = jwt.decode(
                token,
                jwk_key.key,
                algorithms=list(self._settings.supabase_jwt_algorithms),
                audience=self._settings.supabase_jwt_audience,
                issuer=expected_issuer,
                leeway=self._settings.supabase_jwt_clock_skew_seconds,
                options={
                    "require": ["exp", "sub", "aud", "iss", "iat"],
                    "verify_signature": True,
                    "verify_exp": True,
                    "verify_nbf": True,
                    "verify_iat": True,
                    "verify_aud": True,
                    "verify_iss": True,
                },
            )
        except PyJWTError as exc:
            raise _map_jwt_decode_error(exc) from exc

        if not isinstance(payload, dict):
            raise AuthenticationError(
                code="invalid_access_token",
                message="Invalid authentication credentials.",
            )
        return payload

    def _prefilter_legacy_hs256_claims(self, token: str) -> dict[str, Any]:
        """Cheaply rejects obviously invalid/anon/expired HS256 payloads before Auth call."""
        expected_issuer = self._settings.resolved_supabase_jwt_issuer
        try:
            payload = jwt.decode(
                token,
                options={
                    "verify_signature": False,
                    "require": ["exp", "sub", "aud", "iss", "iat"],
                    "verify_exp": True,
                    "verify_nbf": True,
                    "verify_iat": True,
                    "verify_aud": True,
                    "verify_iss": True,
                },
                audience=self._settings.supabase_jwt_audience,
                issuer=expected_issuer,
                leeway=self._settings.supabase_jwt_clock_skew_seconds,
            )
        except PyJWTError as exc:
            raise _map_jwt_decode_error(exc) from exc

        if not isinstance(payload, dict):
            raise AuthenticationError(
                code="invalid_access_token",
                message="Invalid authentication credentials.",
            )
        _validate_verified_claims(payload)
        return payload

    async def _verify_legacy_hs256_via_auth_server(self, token: str) -> dict[str, Any]:
        """Delegates legacy HS256 token verification to Supabase Auth server without JWT secret."""
        prefiltered = self._prefilter_legacy_hs256_claims(token)
        supabase_client = await create_anon_supabase_client(
            self._settings,
            http_client=self._http_client,
        )
        try:
            user_response = await supabase_client.auth.get_user(token)
        except AuthRetryableError as exc:
            _logger.error("Supabase Auth get_user retryable failure")
            raise AuthServiceUnavailableError() from exc
        except (AuthApiError, AuthError) as exc:
            status_val = getattr(exc, "status", None)
            if isinstance(status_val, int) and status_val >= 500:
                _logger.error("Supabase Auth server returned %s", status_val)
                raise AuthServiceUnavailableError() from exc
            raise AuthenticationError(
                code="invalid_access_token",
                message="Invalid authentication credentials.",
            ) from exc
        except (httpx.TimeoutException, httpx.RequestError) as exc:
            _logger.error("Supabase Auth transport failure (%s)", type(exc).__name__)
            raise AuthServiceUnavailableError() from exc

        verified_user = getattr(user_response, "user", None)
        if verified_user is None or str(verified_user.id) != str(prefiltered.get("sub")):
            raise AuthenticationError(
                code="invalid_access_token",
                message="Invalid authentication credentials.",
            )
        return {
            **prefiltered,
            "sub": str(verified_user.id),
            "role": getattr(verified_user, "role", None) or prefiltered.get("role"),
            "is_anonymous": bool(getattr(verified_user, "is_anonymous", False)),
            "email_confirmed_at": getattr(verified_user, "email_confirmed_at", None),
        }

    async def verify_access_token(self, token: str) -> AuthenticatedUser:
        """Independently verifies a Supabase access token and returns a minimal identity model."""
        if not self._settings.is_supabase_configured:
            raise AuthServiceUnavailableError(
                message="Supabase authentication is not configured on the backend."
            )

        clean_token = _validate_jwt_shape(token)
        alg, kid = _extract_validated_header(clean_token, self._settings)

        if alg == "HS256":
            payload = await self._verify_legacy_hs256_via_auth_server(clean_token)
        else:
            payload = await self._verify_asymmetric_jwt(clean_token, kid)

        return _validate_verified_claims(payload)
