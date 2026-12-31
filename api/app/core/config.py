"""Centralized, validated backend configuration using Pydantic Settings."""

import base64
from decimal import Decimal
import ipaddress
import json
import logging
from pathlib import Path
import re
from typing import Annotated, Any, Literal, Self
from urllib.parse import urlsplit

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

API_ROOT_DIR = Path(__file__).resolve().parents[2]
DEFAULT_ENV_FILE = API_ROOT_DIR / ".env"

AppEnvironment = Literal["development", "testing", "production"]
LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]

DEFAULT_LOCAL_CORS_ORIGINS: tuple[str, ...] = (
    "http://localhost:3000",
    "http://127.0.0.1:3000",
)

SUPPORTED_ASYMMETRIC_JWT_ALGS = frozenset({"ES256", "RS256", "EdDSA"})
DEFAULT_ASYMMETRIC_JWT_ALGS: tuple[str, ...] = ("ES256", "RS256")

_LOG_LEVEL_MAP: dict[LogLevel, int] = {
    "DEBUG": logging.DEBUG,
    "INFO": logging.INFO,
    "WARNING": logging.WARNING,
    "ERROR": logging.ERROR,
    "CRITICAL": logging.CRITICAL,
}

_LOCAL_HOSTNAMES = frozenset({"localhost", "127.0.0.1", "0.0.0.0", "::1"})
_API_PREFIX_RE = re.compile(r"^/[a-zA-Z0-9_-]+(?:/[a-zA-Z0-9_-]+)*$")
_BUCKET_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,61}[a-z0-9]$")
_QUEUE_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,62}[a-z0-9]$")
_AI_IDENTIFIER_RE = re.compile(r"^[a-z0-9][a-z0-9._:/-]{1,79}$")
_HOSTNAME_RE = re.compile(
    r"^[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?"
    r"(?:\.[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?)*$"
)
_APP_VERSION_RE = re.compile(r"^[0-9A-Za-z][0-9A-Za-z._+-]{0,31}$")


def _validate_single_origin(raw_origin: str) -> str:
    """Validates and normalizes a single HTTP/HTTPS CORS origin without wildcards or paths."""
    origin = raw_origin.strip()
    if not origin:
        raise ValueError("CORS origins must not contain blank entries.")
    if "*" in origin:
        raise ValueError("Wildcard '*' is not allowed in CORS_ALLOWED_ORIGINS.")

    parsed = urlsplit(origin)
    if parsed.scheme.lower() not in ("http", "https"):
        raise ValueError(f"CORS origin must use http or https scheme: {origin}")
    if not parsed.netloc or not parsed.hostname:
        raise ValueError(f"CORS origin must include a valid hostname: {origin}")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError(f"CORS origin must not include userinfo credentials: {origin}")
    if parsed.path != "" or parsed.query != "" or parsed.fragment != "":
        raise ValueError(
            f"CORS origin must be an origin without path, query, or fragment: {origin}"
        )

    # Accessing parsed.port validates integer range (1..65535) and raises ValueError if invalid.
    _ = parsed.port
    return f"{parsed.scheme.lower()}://{parsed.netloc.lower()}"


def _parse_cors_origins(value: Any) -> tuple[str, ...]:
    """Parses JSON-list, comma-separated, or sequence CORS origins into a clean tuple."""
    if value is None:
        return ()

    raw_items: list[str]
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return ()
        if stripped.startswith("["):
            try:
                decoded = json.loads(stripped)
            except json.JSONDecodeError as exc:
                raise ValueError(
                    "CORS_ALLOWED_ORIGINS JSON list is malformed."
                ) from exc
            if not isinstance(decoded, list) or not all(
                isinstance(item, str) for item in decoded
            ):
                raise ValueError(
                    "CORS_ALLOWED_ORIGINS JSON value must be an array of origin strings."
                )
            raw_items = decoded
        else:
            raw_items = [part.strip() for part in stripped.split(",") if part.strip()]
    elif isinstance(value, (list, tuple, set)):
        if not all(isinstance(item, str) for item in value):
            raise ValueError("CORS_ALLOWED_ORIGINS sequence items must be strings.")
        raw_items = list(value)
    else:
        raise ValueError(
            "CORS_ALLOWED_ORIGINS must be a JSON array, comma-separated string, or sequence."
        )

    normalized: list[str] = []
    seen: set[str] = set()
    for item in raw_items:
        clean = _validate_single_origin(item)
        if clean not in seen:
            seen.add(clean)
            normalized.append(clean)
    return tuple(normalized)


def _is_valid_host(host: str) -> bool:
    """Checks whether host is a valid IPv4/IPv6 literal or DNS hostname without paths."""
    candidate = host.strip("[]")
    try:
        ipaddress.ip_address(candidate)
        return True
    except ValueError:
        return bool(_HOSTNAME_RE.fullmatch(host))


def _normalize_optional_str(value: Any) -> Any:
    """Strips optional environment string values and collapses blank strings to None."""
    if not isinstance(value, str):
        return value
    cleaned = value.strip()
    return cleaned if cleaned else None


def _validate_http_url(raw_url: str, *, field_name: str, allow_path: bool = False) -> str:
    """Validates and normalizes a Supabase project or issuer base URL."""
    cleaned = raw_url.strip().rstrip("/")
    parsed = urlsplit(cleaned)
    if parsed.scheme.lower() not in ("http", "https"):
        raise ValueError(f"{field_name} must use http or https scheme.")
    if not parsed.netloc or not parsed.hostname:
        raise ValueError(f"{field_name} must include a valid hostname.")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError(f"{field_name} must not contain userinfo credentials.")
    if parsed.query != "" or parsed.fragment != "":
        raise ValueError(f"{field_name} must not include query parameters or fragments.")
    if not allow_path and parsed.path != "":
        raise ValueError(f"{field_name} must be a project origin without a path.")
    _ = parsed.port
    normalized_path = parsed.path.rstrip("/")
    return f"{parsed.scheme.lower()}://{parsed.netloc.lower()}{normalized_path}"


def _parse_jwt_algorithms(value: Any) -> tuple[str, ...]:
    """Parses JSON-list or comma-separated asymmetric JWT signing algorithms."""
    if value is None:
        return DEFAULT_ASYMMETRIC_JWT_ALGS

    raw_items: list[str]
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            raise ValueError("SUPABASE_JWT_ALGORITHMS must not be empty.")
        if stripped.startswith("["):
            try:
                decoded = json.loads(stripped)
            except json.JSONDecodeError as exc:
                raise ValueError("SUPABASE_JWT_ALGORITHMS JSON array is malformed.") from exc
            if not isinstance(decoded, list) or not all(isinstance(i, str) for i in decoded):
                raise ValueError("SUPABASE_JWT_ALGORITHMS must be an array of strings.")
            raw_items = decoded
        else:
            raw_items = [part.strip() for part in stripped.split(",") if part.strip()]
    elif isinstance(value, (list, tuple, set)):
        if not all(isinstance(i, str) for i in value):
            raise ValueError("SUPABASE_JWT_ALGORITHMS sequence items must be strings.")
        raw_items = list(value)
    else:
        raise ValueError("SUPABASE_JWT_ALGORITHMS must be a string list or comma-separated string.")

    if not raw_items:
        raise ValueError("SUPABASE_JWT_ALGORITHMS must specify at least one algorithm.")

    normalized: list[str] = []
    seen: set[str] = set()
    for item in raw_items:
        alg = item.strip()
        if alg not in SUPPORTED_ASYMMETRIC_JWT_ALGS:
            raise ValueError(
                f"Unsupported asymmetric JWT algorithm {alg!r}; allowed: {sorted(SUPPORTED_ASYMMETRIC_JWT_ALGS)}."
            )
        if alg not in seen:
            seen.add(alg)
            normalized.append(alg)
    return tuple(normalized)


def _ensure_not_service_role_key(key: str) -> None:
    """Rejects privileged service_role or sb_secret_* keys passed as publishable/anon keys."""
    if key.startswith("sb_secret_"):
        raise ValueError(
            "SUPABASE_PUBLISHABLE_KEY must not contain a secret key ('sb_secret_*')."
        )
    parts = key.split(".")
    if len(parts) != 3:
        return
    try:
        padded = parts[1] + "=" * (-len(parts[1]) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return
    if isinstance(payload, dict) and payload.get("role") == "service_role":
        raise ValueError(
            "SUPABASE_PUBLISHABLE_KEY must not contain a privileged service_role JWT."
        )


def _ensure_is_server_secret_key(key: str) -> None:
    """Rejects public anon/publishable keys mistakenly placed in SUPABASE_SECRET_KEY."""
    if key.startswith("sb_publishable_"):
        raise ValueError(
            "SUPABASE_SECRET_KEY must not contain a public publishable key ('sb_publishable_*')."
        )
    parts = key.split(".")
    if len(parts) != 3:
        return
    try:
        padded = parts[1] + "=" * (-len(parts[1]) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return
    if isinstance(payload, dict) and payload.get("role") in ("anon", "authenticated"):
        raise ValueError(
            "SUPABASE_SECRET_KEY must not contain an unprivileged anon or user JWT."
        )


def _validate_redis_url(raw_url: str) -> str:
    """Validates a Redis connection URI (redis:// or rediss://) without leaking embedded secrets."""
    cleaned = raw_url.strip()
    if any(ch.isspace() for ch in cleaned):
        raise ValueError("REDIS_URL must not contain whitespace or control characters.")

    parsed = urlsplit(cleaned)
    scheme = parsed.scheme.lower()
    if scheme not in ("redis", "rediss"):
        raise ValueError("REDIS_URL must use redis:// or rediss:// scheme.")
    if not parsed.netloc or not parsed.hostname or not _is_valid_host(parsed.hostname):
        raise ValueError("REDIS_URL must include a valid hostname.")
    _ = parsed.port

    if parsed.path not in ("", "/"):
        db_segment = parsed.path.lstrip("/")
        if "/" in db_segment or not db_segment.isdigit():
            raise ValueError("REDIS_URL path must be empty or a numeric Redis database index (e.g. /0).")
        db_index = int(db_segment)
        if not (0 <= db_index <= 15):
            raise ValueError("REDIS_URL database index must be between 0 and 15.")

    return cleaned


def redact_redis_url(raw_url: str | None) -> str | None:
    """Strips username/password credentials from REDIS_URL before diagnostics output."""
    if not raw_url:
        return None
    parsed = urlsplit(raw_url)
    host = parsed.hostname or "unknown"
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    port_part = f":{parsed.port}" if parsed.port is not None else ""
    db_part = parsed.path if parsed.path else ""
    return f"{parsed.scheme.lower()}://{host}{port_part}{db_part}"


def _normalize_ai_identifier(value: Any, *, field_name: str) -> str | None:
    """Normalizes and validates a provider or model identifier (lowercase, safe characters only)."""
    cleaned = _normalize_optional_str(value)
    if cleaned is None:
        return None
    normalized = str(cleaned).lower()
    if any(ch.isspace() for ch in normalized) or not _AI_IDENTIFIER_RE.fullmatch(normalized):
        raise ValueError(
            f"{field_name} must be 2-80 characters using lowercase letters, digits, '.', '_', ':', '/', or '-'."
        )
    return normalized


def _validate_ai_credential(value: Any, *, field_name: str) -> str | None:
    """Validates an optional AI backend credential string without exposing its value in errors."""
    cleaned = _normalize_optional_str(value)
    if cleaned is None:
        return None
    text = str(cleaned)
    if any(ch.isspace() for ch in text):
        raise ValueError(f"{field_name} must not contain whitespace or control characters.")
    if text.startswith(("sb_publishable_", "sb_secret_")):
        raise ValueError(f"{field_name} must not contain a Supabase key.")
    return text


class Settings(BaseSettings):
    """Typed application settings loaded with OS environment > .env > defaults precedence."""

    model_config = SettingsConfigDict(
        env_file=DEFAULT_ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
        frozen=True,
        case_sensitive=False,
    )

    app_name: str = Field(default="Ruumivo API", min_length=1, max_length=120)
    app_version: str = Field(default="0.1.0", min_length=1, max_length=32)
    app_env: AppEnvironment = Field(default="development")
    app_debug: bool = Field(default=False)
    app_host: str = Field(default="127.0.0.1", min_length=1, max_length=255)
    app_port: int = Field(default=8000, ge=1, le=65535)
    api_v1_prefix: str = Field(default="/api/v1")
    log_level: LogLevel = Field(default="INFO")
    api_docs_enabled: bool = Field(default=True)
    cors_allowed_origins: Annotated[tuple[str, ...], NoDecode] = Field(
        default=DEFAULT_LOCAL_CORS_ORIGINS
    )

    # Supabase authentication & user-scoped database settings (optional for unauthenticated /health)
    supabase_url: str | None = Field(default=None)
    supabase_publishable_key: str | None = Field(default=None, repr=False)
    # Strictly isolated server-side Supabase Storage/RPC credential (NEVER expose to frontend/client bundles).
    supabase_secret_key: str | None = Field(default=None, repr=False)
    supabase_jwt_issuer: str | None = Field(default=None)
    supabase_jwt_audience: str = Field(default="authenticated", min_length=1, max_length=120)
    supabase_jwt_algorithms: Annotated[tuple[str, ...], NoDecode] = Field(
        default=DEFAULT_ASYMMETRIC_JWT_ALGS
    )
    supabase_allow_legacy_hs256: bool = Field(default=False)
    supabase_jwks_cache_ttl_seconds: int = Field(default=600, ge=30, le=86400)
    supabase_jwks_refresh_cooldown_seconds: int = Field(default=60, ge=5, le=3600)
    supabase_jwt_clock_skew_seconds: int = Field(default=5, ge=0, le=30)
    supabase_http_timeout_seconds: float = Field(default=5.0, ge=1.0, le=30.0)

    # Room photograph upload, image normalization & private Storage defaults
    room_originals_bucket: str = Field(default="room-originals", min_length=3, max_length=63)
    room_image_max_bytes: int = Field(default=15 * 1024 * 1024, ge=1024, le=50 * 1024 * 1024)
    room_image_min_dimension: int = Field(default=256, ge=64, le=2048)
    room_image_max_dimension: int = Field(default=8192, ge=512, le=16384)
    room_image_max_pixels: int = Field(default=32_000_000, ge=65_536, le=100_000_000)
    room_image_output_max_dimension: int = Field(default=2048, ge=256, le=4096)
    room_image_jpeg_quality: int = Field(default=90, ge=50, le=98)
    room_image_signed_url_ttl_seconds: int = Field(default=300, ge=30, le=3600)
    generated_designs_bucket: str = Field(default="generated-designs", min_length=3, max_length=63)
    generated_design_signed_url_ttl_seconds: int = Field(default=300, ge=30, le=3600)

    # Redis & background worker configuration (optional for /health and unrelated endpoints)
    redis_url: str | None = Field(default=None, repr=False)
    redis_connect_timeout_seconds: float = Field(default=5.0, ge=0.5, le=30.0)
    redis_socket_timeout_seconds: float = Field(default=5.0, ge=0.5, le=60.0)
    redis_max_connections: int = Field(default=20, ge=1, le=200)
    job_default_timeout_seconds: int = Field(default=300, ge=5, le=3600)
    job_max_retries: int = Field(default=3, ge=0, le=10)
    job_retry_backoff_base_seconds: float = Field(default=5.0, ge=0.5, le=300.0)
    job_result_ttl_seconds: int = Field(default=86400, ge=60, le=604800)
    job_lease_ttl_seconds: int = Field(default=360, ge=15, le=7200)
    job_queue_name: str = Field(default="ruumivo-default", min_length=3, max_length=64)
    job_max_pending_per_user: int = Field(default=5, ge=1, le=100)
    job_queue_max_depth: int = Field(default=1000, ge=10, le=100000)
    job_max_payload_bytes: int = Field(default=8192, ge=256, le=65536)
    enable_diagnostic_jobs: bool = Field(default=True)

    # AI provider integration settings (disabled by default; no live vendor SDK calls until approved)
    ai_enabled: bool = Field(default=False)
    ai_vision_provider: str | None = Field(default=None)
    ai_vision_model: str | None = Field(default=None)
    ai_vision_api_key: str | None = Field(default=None, repr=False)
    ai_image_provider: str | None = Field(default=None)
    ai_image_model: str | None = Field(default=None)
    ai_image_api_key: str | None = Field(default=None, repr=False)
    ai_request_timeout_seconds: float = Field(default=120.0, ge=1.0, le=600.0)
    ai_max_retries: int = Field(default=0, ge=0, le=3)
    ai_max_input_image_bytes: int = Field(
        default=15 * 1024 * 1024, ge=1024, le=50 * 1024 * 1024
    )
    ai_max_output_images: int = Field(default=1, ge=1, le=3)
    ai_live_tests_enabled: bool = Field(default=False)
    ai_test_adapters_enabled: bool = Field(default=False)
    ai_generation_enabled: bool = Field(default=False)
    ai_generation_max_output_bytes: int = Field(
        default=20 * 1024 * 1024, ge=1024, le=50 * 1024 * 1024
    )
    ai_generation_max_output_pixels: int = Field(
        default=16_777_216, ge=65_536, le=67_108_864
    )
    ai_generation_max_output_images: int | None = Field(default=None, ge=1, le=3)
    ai_generation_timeout_seconds: float | None = Field(default=None, ge=1.0, le=600.0)
    ai_generation_max_retries: int | None = Field(default=None, ge=0, le=3)
    ai_generation_live_tests_enabled: bool = Field(default=False)
    ai_workflow_enabled: bool = Field(default=False)
    ai_generation_emergency_disable: bool = Field(default=True)
    ai_generation_max_concurrent_per_user: int = Field(default=1, ge=1, le=5)
    ai_generation_max_variations: int = Field(default=4, ge=1, le=4)
    ai_generation_variation_concurrency: int = Field(default=1, ge=1, le=1)
    ai_generation_estimated_cost_usd: float = Field(default=0.04, ge=0.0, le=10.0)
    ai_analysis_estimated_cost_usd: float = Field(default=0.01, ge=0.0, le=10.0)
    ai_geometry_eval_estimated_cost_usd: float = Field(default=0.01, ge=0.0, le=10.0)
    ai_workflow_deadline_seconds: int = Field(default=300, ge=30, le=1800)
    ai_consent_policy_version: str = Field(default="dpdp-v1", min_length=2, max_length=64)
    ai_allow_simulated_workflows: bool = Field(default=False)
    # PART 12.13 Cost Controls, Quotas, Emergency Sub-Gates & Rate Limits (fail-closed defaults)
    ai_vision_enabled: bool = Field(default=False)
    ai_image_generation_enabled: bool = Field(default=False)
    ai_quota_max_requests_per_day: int = Field(default=3, ge=0, le=1000)
    ai_quota_max_designs_per_day: int = Field(default=6, ge=0, le=2000)
    ai_quota_max_designs_per_month: int = Field(default=30, ge=0, le=50000)
    ai_quota_max_pending_groups: int = Field(default=2, ge=1, le=20)
    ai_global_daily_budget_usd: Decimal | None = Field(default=None, ge=Decimal("0"))
    ai_global_monthly_budget_usd: Decimal | None = Field(default=None, ge=Decimal("0"))
    ai_credits_enabled: bool = Field(default=False)
    ai_credits_per_design: int = Field(default=0, ge=0, le=100)
    ai_rate_limit_submit_per_min: int = Field(default=10, ge=1, le=300)
    ai_rate_limit_poll_per_min: int = Field(default=60, ge=1, le=600)
    ai_admin_endpoints_enabled: bool = Field(default=False)
    # PART 13.2 Admin Authentication & RBAC (fail-closed defaults)
    admin_rbac_enabled: bool = Field(default=False)
    admin_role_mutations_enabled: bool = Field(default=False)
    admin_require_mfa_for_sensitive_ops: bool = Field(default=True)
    admin_require_verified_email: bool = Field(default=True)
    admin_recent_auth_max_age_seconds: int = Field(default=900, ge=60, le=3600)
    # PART 13.12 AI Furniture Recognition & Catalogue Matching (fail-closed defaults)
    ai_furniture_recognition_enabled: bool = Field(default=False)
    ai_furniture_matching_enabled: bool = Field(default=False)
    ai_furniture_max_objects: int = Field(default=25, ge=1, le=50)
    ai_furniture_max_candidates: int = Field(default=50, ge=1, le=200)
    ai_furniture_max_matches: int = Field(default=5, ge=1, le=20)
    ai_furniture_live_tests_enabled: bool = Field(default=False)
    # PART 14.1 Room Customization Foundation (fail-closed defaults)
    ai_room_customization_enabled: bool = Field(default=False)
    ai_furniture_replacement_enabled: bool = Field(default=False)
    ai_furniture_replacement_max_outputs: int = Field(default=1, ge=1, le=1)
    ai_furniture_replacement_max_retries: int = Field(default=0, ge=0, le=0)
    ai_furniture_replacement_timeout_seconds: int = Field(default=120, ge=15, le=300)
    ai_furniture_replacement_live_tests_enabled: bool = Field(default=False)
    ai_furniture_addition_enabled: bool = Field(default=False)
    ai_furniture_removal_enabled: bool = Field(default=False)
    ai_furniture_edit_max_outputs: int = Field(default=1, ge=1, le=1)
    ai_furniture_edit_max_retries: int = Field(default=0, ge=0, le=0)
    ai_furniture_edit_timeout_seconds: int = Field(default=120, ge=15, le=300)
    ai_furniture_edit_live_tests_enabled: bool = Field(default=False)
    ai_material_customization_enabled: bool = Field(default=False)
    ai_furniture_color_enabled: bool = Field(default=False)
    ai_furniture_material_enabled: bool = Field(default=False)
    ai_furniture_texture_enabled: bool = Field(default=False)
    ai_furniture_finish_enabled: bool = Field(default=False)
    ai_appearance_edit_max_outputs: int = Field(default=1, ge=1, le=1)
    ai_appearance_edit_max_retries: int = Field(default=0, ge=0, le=0)
    ai_appearance_edit_timeout_seconds: int = Field(default=120, ge=15, le=300)
    ai_appearance_edit_live_tests_enabled: bool = Field(default=False)
    ai_customization_live_tests_enabled: bool = Field(default=False)

    @field_validator("app_name", mode="before")
    @classmethod
    def _clean_app_name(cls, value: Any) -> Any:
        if not isinstance(value, str):
            return value
        cleaned = value.strip()
        if any(ch in cleaned for ch in ("\r", "\n", "\t")):
            raise ValueError("APP_NAME must not contain control characters.")
        return cleaned

    @field_validator("app_version", mode="before")
    @classmethod
    def _clean_app_version(cls, value: Any) -> Any:
        if not isinstance(value, str):
            return value
        cleaned = value.strip()
        if not _APP_VERSION_RE.fullmatch(cleaned):
            raise ValueError(
                "APP_VERSION must contain only version characters (letters, digits, '.', '_', '+', '-')."
            )
        return cleaned

    @field_validator("app_env", mode="before")
    @classmethod
    def _normalize_app_env(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @field_validator("log_level", mode="before")
    @classmethod
    def _normalize_log_level(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip().upper()
        return value

    @field_validator("app_host")
    @classmethod
    def _validate_app_host(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned or not _is_valid_host(cleaned):
            raise ValueError(f"APP_HOST must be a valid IP address or hostname: {value!r}")
        return cleaned

    @field_validator("api_v1_prefix")
    @classmethod
    def _validate_api_prefix(cls, value: str) -> str:
        cleaned = value.strip()
        if not _API_PREFIX_RE.fullmatch(cleaned):
            raise ValueError(
                "API_V1_PREFIX must start with '/' and have no trailing '/' or whitespace (e.g. '/api/v1')."
            )
        return cleaned

    @field_validator("cors_allowed_origins", mode="before")
    @classmethod
    def _validate_cors_origins(cls, value: Any) -> tuple[str, ...]:
        return _parse_cors_origins(value)

    @field_validator("supabase_url", mode="before")
    @classmethod
    def _validate_supabase_url(cls, value: Any) -> str | None:
        cleaned = _normalize_optional_str(value)
        if cleaned is None:
            return None
        return _validate_http_url(cleaned, field_name="SUPABASE_URL", allow_path=False)

    @field_validator("supabase_publishable_key", mode="before")
    @classmethod
    def _validate_supabase_publishable_key(cls, value: Any) -> str | None:
        cleaned = _normalize_optional_str(value)
        if cleaned is None:
            return None
        if any(ch.isspace() for ch in cleaned):
            raise ValueError("SUPABASE_PUBLISHABLE_KEY must not contain whitespace.")
        _ensure_not_service_role_key(cleaned)
        return cleaned

    @field_validator("supabase_secret_key", mode="before")
    @classmethod
    def _validate_supabase_secret_key(cls, value: Any) -> str | None:
        cleaned = _normalize_optional_str(value)
        if cleaned is None:
            return None
        if any(ch.isspace() for ch in cleaned):
            raise ValueError("SUPABASE_SECRET_KEY must not contain whitespace.")
        _ensure_is_server_secret_key(cleaned)
        return cleaned

    @field_validator("room_originals_bucket", mode="before")
    @classmethod
    def _validate_room_originals_bucket(cls, value: Any) -> Any:
        if isinstance(value, str):
            cleaned = value.strip()
            if not _BUCKET_NAME_RE.fullmatch(cleaned):
                raise ValueError(
                    "ROOM_ORIGINALS_BUCKET must use lowercase letters, digits, and hyphens (3-63 chars)."
                )
            return cleaned
        return value

    @field_validator("supabase_jwt_issuer", mode="before")
    @classmethod
    def _validate_supabase_jwt_issuer(cls, value: Any) -> str | None:
        cleaned = _normalize_optional_str(value)
        if cleaned is None:
            return None
        return _validate_http_url(cleaned, field_name="SUPABASE_JWT_ISSUER", allow_path=True)

    @field_validator("supabase_jwt_audience", mode="before")
    @classmethod
    def _validate_supabase_jwt_audience(cls, value: Any) -> Any:
        if isinstance(value, str):
            cleaned = value.strip()
            if not cleaned or any(ch.isspace() for ch in cleaned):
                raise ValueError("SUPABASE_JWT_AUDIENCE must be non-empty without whitespace.")
            return cleaned
        return value

    @field_validator("supabase_jwt_algorithms", mode="before")
    @classmethod
    def _validate_supabase_jwt_algorithms(cls, value: Any) -> tuple[str, ...]:
        return _parse_jwt_algorithms(value)

    @field_validator("redis_url", mode="before")
    @classmethod
    def _validate_redis_url_field(cls, value: Any) -> str | None:
        cleaned = _normalize_optional_str(value)
        if cleaned is None:
            return None
        return _validate_redis_url(cleaned)

    @field_validator("job_queue_name", mode="before")
    @classmethod
    def _validate_job_queue_name(cls, value: Any) -> Any:
        if isinstance(value, str):
            cleaned = value.strip().lower()
            if not _QUEUE_NAME_RE.fullmatch(cleaned):
                raise ValueError(
                    "JOB_QUEUE_NAME must use lowercase letters, digits, '-' or '_' (3-64 chars)."
                )
            return cleaned
        return value

    @field_validator("ai_vision_provider", mode="before")
    @classmethod
    def _validate_ai_vision_provider(cls, value: Any) -> str | None:
        return _normalize_ai_identifier(value, field_name="AI_VISION_PROVIDER")

    @field_validator("ai_vision_model", mode="before")
    @classmethod
    def _validate_ai_vision_model(cls, value: Any) -> str | None:
        return _normalize_ai_identifier(value, field_name="AI_VISION_MODEL")

    @field_validator("ai_vision_api_key", mode="before")
    @classmethod
    def _validate_ai_vision_api_key(cls, value: Any) -> str | None:
        return _validate_ai_credential(value, field_name="AI_VISION_API_KEY")

    @field_validator("ai_image_provider", mode="before")
    @classmethod
    def _validate_ai_image_provider(cls, value: Any) -> str | None:
        return _normalize_ai_identifier(value, field_name="AI_IMAGE_PROVIDER")

    @field_validator("ai_image_model", mode="before")
    @classmethod
    def _validate_ai_image_model(cls, value: Any) -> str | None:
        return _normalize_ai_identifier(value, field_name="AI_IMAGE_MODEL")

    @field_validator("ai_image_api_key", mode="before")
    @classmethod
    def _validate_ai_image_api_key(cls, value: Any) -> str | None:
        return _validate_ai_credential(value, field_name="AI_IMAGE_API_KEY")

    @model_validator(mode="after")
    def _validate_environment_constraints(self) -> Self:
        if bool(self.supabase_url) != bool(self.supabase_publishable_key):
            raise ValueError(
                "SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY must both be set when configuring Supabase."
            )

        if self.supabase_secret_key is not None and not self.is_supabase_configured:
            raise ValueError(
                "SUPABASE_SECRET_KEY requires SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY to be configured."
            )

        if self.room_image_max_dimension < self.room_image_min_dimension:
            raise ValueError(
                "ROOM_IMAGE_MAX_DIMENSION must be greater than or equal to ROOM_IMAGE_MIN_DIMENSION."
            )

        if self.room_image_output_max_dimension < self.room_image_min_dimension:
            raise ValueError(
                "ROOM_IMAGE_OUTPUT_MAX_DIMENSION must be greater than or equal to ROOM_IMAGE_MIN_DIMENSION."
            )

        if self.job_lease_ttl_seconds <= self.job_default_timeout_seconds:
            raise ValueError(
                "JOB_LEASE_TTL_SECONDS must be strictly greater than JOB_DEFAULT_TIMEOUT_SECONDS."
            )

        if (self.ai_vision_provider is None) != (self.ai_vision_model is None):
            raise ValueError(
                "AI_VISION_PROVIDER and AI_VISION_MODEL must both be set when configuring AI vision."
            )

        if (self.ai_image_provider is None) != (self.ai_image_model is None):
            raise ValueError(
                "AI_IMAGE_PROVIDER and AI_IMAGE_MODEL must both be set when configuring AI image generation."
            )

        if self.ai_live_tests_enabled and not self.ai_enabled:
            raise ValueError(
                "AI_LIVE_TESTS_ENABLED cannot be true when AI_ENABLED is false."
            )

        if self.ai_enabled and not (
            self.is_ai_vision_configured or self.is_ai_image_configured
        ):
            raise ValueError(
                "AI_ENABLED=true requires at least one configured provider and model pair."
            )

        if (
            self.ai_vision_provider == "deterministic_test"
            or self.ai_image_provider == "deterministic_test"
        ) and not self.ai_test_adapters_enabled:
            raise ValueError(
                "AI_TEST_ADAPTERS_ENABLED must be true to select deterministic_test AI adapters."
            )

        if self.ai_generation_enabled and not self.ai_enabled:
            raise ValueError("AI_ENABLED must be true before enabling AI_GENERATION_ENABLED.")

        if self.ai_generation_enabled and not self.is_ai_image_configured:
            raise ValueError(
                "AI_IMAGE_PROVIDER and AI_IMAGE_MODEL must be configured before enabling AI_GENERATION_ENABLED."
            )

        if self.ai_generation_live_tests_enabled and not (
            self.ai_enabled and self.ai_generation_enabled
        ):
            raise ValueError(
                "AI_ENABLED and AI_GENERATION_ENABLED must be true to enable AI_GENERATION_LIVE_TESTS_ENABLED."
            )

        if self.resolved_generation_timeout_seconds > self.job_default_timeout_seconds:
            raise ValueError(
                "Resolved AI generation timeout must not exceed JOB_DEFAULT_TIMEOUT_SECONDS."
            )

        if self.supabase_jwt_issuer is not None:
            if not self.supabase_url:
                raise ValueError(
                    "SUPABASE_JWT_ISSUER requires SUPABASE_URL to be configured."
                )
            expected_issuer = f"{self.supabase_url}/auth/v1"
            if self.supabase_jwt_issuer != expected_issuer:
                raise ValueError(
                    "SUPABASE_JWT_ISSUER must match the configured project's '<SUPABASE_URL>/auth/v1' issuer."
                )

        if self.app_env == "production":
            if self.app_debug:
                raise ValueError("APP_DEBUG must be false when APP_ENV=production.")

            if "api_docs_enabled" in self.model_fields_set:
                if self.api_docs_enabled:
                    raise ValueError(
                        "API_DOCS_ENABLED must be false when APP_ENV=production."
                    )
            else:
                object.__setattr__(self, "api_docs_enabled", False)

            if (
                "cors_allowed_origins" not in self.model_fields_set
                or not self.cors_allowed_origins
            ):
                raise ValueError(
                    "CORS_ALLOWED_ORIGINS must explicitly configure non-empty HTTPS origin(s) in production."
                )

            for origin in self.cors_allowed_origins:
                parsed = urlsplit(origin)
                hostname = (parsed.hostname or "").lower()
                if parsed.scheme != "https":
                    raise ValueError(
                        f"Production CORS origins must use https:// scheme: {origin}"
                    )
                if hostname in _LOCAL_HOSTNAMES:
                    raise ValueError(
                        f"Production CORS origins cannot target localhost or loopback addresses: {origin}"
                    )

            if self.supabase_url is not None:
                sb_parsed = urlsplit(self.supabase_url)
                sb_host = (sb_parsed.hostname or "").lower()
                if sb_parsed.scheme != "https":
                    raise ValueError("SUPABASE_URL must use https:// in production.")
                if sb_host in _LOCAL_HOSTNAMES:
                    raise ValueError(
                        "SUPABASE_URL cannot target localhost or loopback addresses in production."
                    )

            if "enable_diagnostic_jobs" in self.model_fields_set:
                if self.enable_diagnostic_jobs:
                    raise ValueError(
                        "ENABLE_DIAGNOSTIC_JOBS must be false when APP_ENV=production."
                    )
            else:
                object.__setattr__(self, "enable_diagnostic_jobs", False)

            if self.redis_url is not None:
                rd_parsed = urlsplit(self.redis_url)
                rd_host = (rd_parsed.hostname or "").lower()
                if rd_parsed.scheme.lower() != "rediss":
                    raise ValueError("REDIS_URL must use rediss:// TLS encryption in production.")
                if rd_host in _LOCAL_HOSTNAMES:
                    raise ValueError(
                        "REDIS_URL cannot target localhost or loopback addresses in production."
                    )

            if self.ai_live_tests_enabled:
                raise ValueError("AI_LIVE_TESTS_ENABLED must be false when APP_ENV=production.")

            if self.ai_test_adapters_enabled:
                raise ValueError("AI_TEST_ADAPTERS_ENABLED must be false when APP_ENV=production.")

            if (
                self.ai_vision_provider == "deterministic_test"
                or self.ai_image_provider == "deterministic_test"
            ):
                raise ValueError(
                    "Deterministic test AI adapters cannot be configured when APP_ENV=production."
                )

            if self.ai_generation_enabled:
                raise ValueError(
                    "AI_GENERATION_ENABLED must be false when APP_ENV=production until stakeholder approval."
                )

            if self.ai_generation_live_tests_enabled:
                raise ValueError(
                    "AI_GENERATION_LIVE_TESTS_ENABLED must be false when APP_ENV=production."
                )

            if self.ai_workflow_enabled:
                raise ValueError(
                    "AI_WORKFLOW_ENABLED must remain false when APP_ENV=production until stakeholder approval."
                )

            if self.ai_allow_simulated_workflows:
                raise ValueError(
                    "AI_ALLOW_SIMULATED_WORKFLOWS must be false when APP_ENV=production."
                )

            if self.ai_furniture_recognition_enabled:
                raise ValueError(
                    "AI_FURNITURE_RECOGNITION_ENABLED must remain false when APP_ENV=production until readiness approval."
                )

            if (
                self.ai_furniture_live_tests_enabled
                or self.ai_furniture_replacement_live_tests_enabled
                or self.ai_furniture_edit_live_tests_enabled
                or self.ai_appearance_edit_live_tests_enabled
                or self.ai_customization_live_tests_enabled
            ):
                raise ValueError(
                    "AI furniture and customization live test flags must be false when APP_ENV=production."
                )

            if (
                self.ai_room_customization_enabled
                or self.ai_furniture_replacement_enabled
                or self.ai_furniture_addition_enabled
                or self.ai_furniture_removal_enabled
                or self.ai_material_customization_enabled
                or self.ai_furniture_color_enabled
                or self.ai_furniture_material_enabled
                or self.ai_furniture_texture_enabled
                or self.ai_furniture_finish_enabled
            ):
                raise ValueError(
                    "PART 14 AI customization flags must remain false when APP_ENV=production until readiness approval."
                )

        return self

    @property
    def numeric_log_level(self) -> int:
        """Returns the Python logging integer constant corresponding to log_level."""
        return _LOG_LEVEL_MAP[self.log_level]

    @property
    def is_production(self) -> bool:
        """Indicates whether runtime security restrictions for production apply."""
        return self.app_env == "production"

    @property
    def docs_url(self) -> str | None:
        """Returns Swagger UI path when API documentation is enabled, else None."""
        return "/docs" if self.api_docs_enabled else None

    @property
    def redoc_url(self) -> str | None:
        """Returns ReDoc path when API documentation is enabled, else None."""
        return "/redoc" if self.api_docs_enabled else None

    @property
    def openapi_url(self) -> str | None:
        """Returns OpenAPI JSON schema path when API documentation is enabled, else None."""
        return "/openapi.json" if self.api_docs_enabled else None

    @property
    def is_supabase_configured(self) -> bool:
        """Indicates whether Supabase project URL and publishable/anon key are both configured."""
        return bool(self.supabase_url and self.supabase_publishable_key)

    @property
    def is_storage_admin_configured(self) -> bool:
        """Indicates whether server-only Supabase Storage credential is configured."""
        return bool(self.is_supabase_configured and self.supabase_secret_key)

    @property
    def is_redis_configured(self) -> bool:
        """Indicates whether a validated REDIS_URL is configured."""
        return bool(self.redis_url)

    @property
    def is_ai_vision_configured(self) -> bool:
        """Indicates whether both vision provider and model identifiers are configured."""
        return bool(self.ai_vision_provider and self.ai_vision_model)

    @property
    def is_ai_image_configured(self) -> bool:
        """Indicates whether both image provider and model identifiers are configured."""
        return bool(self.ai_image_provider and self.ai_image_model)

    @property
    def resolved_job_queue_name(self) -> str:
        """Namespaces queue names by APP_ENV to isolate dev, test, and prod workers."""
        prefix = f"{self.app_env}-"
        if self.job_queue_name.startswith(prefix):
            return self.job_queue_name
        return f"{prefix}{self.job_queue_name}"

    @property
    def resolved_supabase_jwt_issuer(self) -> str | None:
        """Returns validated Supabase Auth issuer URI for configured project tokens."""
        if not self.supabase_url:
            return None
        return self.supabase_jwt_issuer or f"{self.supabase_url}/auth/v1"

    @property
    def resolved_supabase_jwks_url(self) -> str | None:
        """Returns trusted project JWKS endpoint derived solely from validated issuer URL."""
        issuer = self.resolved_supabase_jwt_issuer
        return f"{issuer}/.well-known/jwks.json" if issuer else None

    @property
    def resolved_generation_max_output_images(self) -> int:
        """Returns effective output image limit, reusing AI_MAX_OUTPUT_IMAGES unless overridden."""
        if self.ai_generation_max_output_images is not None:
            return min(self.ai_generation_max_output_images, self.ai_max_output_images)
        return self.ai_max_output_images

    @property
    def resolved_generation_timeout_seconds(self) -> float:
        """Returns effective generation timeout, bounded by AI_REQUEST_TIMEOUT_SECONDS."""
        if self.ai_generation_timeout_seconds is not None:
            return min(self.ai_generation_timeout_seconds, self.ai_request_timeout_seconds)
        return self.ai_request_timeout_seconds

    @property
    def resolved_generation_max_retries(self) -> int:
        """Returns effective retry limit, reusing AI_MAX_RETRIES unless explicitly bounded."""
        if self.ai_generation_max_retries is not None:
            return min(self.ai_generation_max_retries, self.ai_max_retries)
        return self.ai_max_retries

    def safe_summary(self) -> dict[str, Any]:
        """Returns strictly non-secret configuration fields safe for startup logs."""
        return {
            "app_name": self.app_name,
            "app_version": self.app_version,
            "app_env": self.app_env,
            "app_debug": self.app_debug,
            "app_host": self.app_host,
            "app_port": self.app_port,
            "api_v1_prefix": self.api_v1_prefix,
            "log_level": self.log_level,
            "api_docs_enabled": self.api_docs_enabled,
            "cors_allowed_origins": list(self.cors_allowed_origins),
            "supabase_configured": self.is_supabase_configured,
            "supabase_storage_admin_configured": self.is_storage_admin_configured,
            "redis_configured": self.is_redis_configured,
            "job_queue_name": self.resolved_job_queue_name,
            "enable_diagnostic_jobs": self.enable_diagnostic_jobs,
            "supabase_jwt_audience": self.supabase_jwt_audience,
            "supabase_jwt_algorithms": list(self.supabase_jwt_algorithms),
            "supabase_allow_legacy_hs256": self.supabase_allow_legacy_hs256,
            "ai_enabled": self.ai_enabled,
            "ai_vision_provider": self.ai_vision_provider,
            "ai_vision_model": self.ai_vision_model,
            "ai_vision_credentials_configured": self.ai_vision_api_key is not None,
            "ai_image_provider": self.ai_image_provider,
            "ai_image_model": self.ai_image_model,
            "ai_image_credentials_configured": self.ai_image_api_key is not None,
            "ai_request_timeout_seconds": self.ai_request_timeout_seconds,
            "ai_max_retries": self.ai_max_retries,
            "ai_max_input_image_bytes": self.ai_max_input_image_bytes,
            "ai_max_output_images": self.ai_max_output_images,
            "ai_live_tests_enabled": self.ai_live_tests_enabled,
            "ai_test_adapters_enabled": self.ai_test_adapters_enabled,
            "ai_generation_enabled": self.ai_generation_enabled,
            "ai_generation_max_output_bytes": self.ai_generation_max_output_bytes,
            "ai_generation_max_output_pixels": self.ai_generation_max_output_pixels,
            "ai_generation_max_output_images": self.resolved_generation_max_output_images,
            "ai_generation_timeout_seconds": self.resolved_generation_timeout_seconds,
            "ai_generation_max_retries": self.resolved_generation_max_retries,
            "ai_generation_live_tests_enabled": self.ai_generation_live_tests_enabled,
            "generated_designs_bucket": self.generated_designs_bucket,
            "generated_design_signed_url_ttl_seconds": self.generated_design_signed_url_ttl_seconds,
            "ai_workflow_enabled": self.ai_workflow_enabled,
            "ai_generation_emergency_disable": self.ai_generation_emergency_disable,
            "ai_generation_max_concurrent_per_user": self.ai_generation_max_concurrent_per_user,
            "ai_generation_max_variations": self.ai_generation_max_variations,
            "ai_generation_variation_concurrency": self.ai_generation_variation_concurrency,
            "ai_workflow_deadline_seconds": self.ai_workflow_deadline_seconds,
            "ai_consent_policy_version": self.ai_consent_policy_version,
            "ai_allow_simulated_workflows": self.ai_allow_simulated_workflows,
            "ai_vision_enabled": self.ai_vision_enabled,
            "ai_image_generation_enabled": self.ai_image_generation_enabled,
            "ai_quota_max_requests_per_day": self.ai_quota_max_requests_per_day,
            "ai_quota_max_designs_per_day": self.ai_quota_max_designs_per_day,
            "ai_quota_max_designs_per_month": self.ai_quota_max_designs_per_month,
            "ai_quota_max_pending_groups": self.ai_quota_max_pending_groups,
            "ai_global_budget_configured": (
                self.ai_global_daily_budget_usd is not None
                or self.ai_global_monthly_budget_usd is not None
            ),
            "ai_credits_enabled": self.ai_credits_enabled,
            "ai_admin_endpoints_enabled": self.ai_admin_endpoints_enabled,
            "admin_rbac_enabled": self.admin_rbac_enabled,
            "admin_role_mutations_enabled": self.admin_role_mutations_enabled,
            "admin_require_mfa_for_sensitive_ops": self.admin_require_mfa_for_sensitive_ops,
            "admin_require_verified_email": self.admin_require_verified_email,
        }


def get_settings(
    *,
    env_file: Path | str | None = DEFAULT_ENV_FILE,
    **overrides: Any,
) -> Settings:
    """Creates a fresh validated Settings instance without mutable global state."""
    return Settings(_env_file=env_file, **overrides)
