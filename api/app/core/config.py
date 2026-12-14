"""Centralized, validated backend configuration using Pydantic Settings."""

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

_LOG_LEVEL_MAP: dict[LogLevel, int] = {
    "DEBUG": logging.DEBUG,
    "INFO": logging.INFO,
    "WARNING": logging.WARNING,
    "ERROR": logging.ERROR,
    "CRITICAL": logging.CRITICAL,
}

_LOCAL_HOSTNAMES = frozenset({"localhost", "127.0.0.1", "0.0.0.0", "::1"})
_API_PREFIX_RE = re.compile(r"^/[a-zA-Z0-9_-]+(?:/[a-zA-Z0-9_-]+)*$")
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

    @model_validator(mode="after")
    def _validate_environment_constraints(self) -> Self:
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
        }


def get_settings(
    *,
    env_file: Path | str | None = DEFAULT_ENV_FILE,
    **overrides: Any,
) -> Settings:
    """Creates a fresh validated Settings instance without mutable global state."""
    return Settings(_env_file=env_file, **overrides)
