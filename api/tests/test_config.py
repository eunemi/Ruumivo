"""Isolated unit tests for centralized Pydantic Settings and structured logging."""

import io
import json
import logging
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from pydantic import ValidationError

from app.core.config import DEFAULT_LOCAL_CORS_ORIGINS, get_settings
from app.core.logging import configure_logging
from app.middleware.request_id import bind_request_id, reset_request_id


class ConfigValidationTests(unittest.TestCase):
    """Covers environment parsing, precedence, validation, and production hardening."""

    def test_development_defaults_when_env_file_absent(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            settings = get_settings(env_file=None)

        self.assertEqual(settings.app_name, "Ruumivo API")
        self.assertEqual(settings.app_version, "0.1.0")
        self.assertEqual(settings.app_env, "development")
        self.assertFalse(settings.app_debug)
        self.assertEqual(settings.app_host, "127.0.0.1")
        self.assertEqual(settings.app_port, 8000)
        self.assertEqual(settings.api_v1_prefix, "/api/v1")
        self.assertEqual(settings.log_level, "INFO")
        self.assertTrue(settings.api_docs_enabled)
        self.assertEqual(settings.cors_allowed_origins, DEFAULT_LOCAL_CORS_ORIGINS)

    def test_env_precedence_os_overrides_dotenv_and_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            env_path = Path(tmpdir) / ".env"
            env_path.write_text(
                "\n".join(
                    [
                        "APP_NAME=From Dotenv",
                        "APP_PORT=8100",
                        "LOG_LEVEL=debug",
                        'CORS_ALLOWED_ORIGINS=["http://localhost:3000"]',
                    ]
                ),
                encoding="utf-8",
            )
            with patch.dict(
                os.environ,
                {
                    "APP_PORT": "8200",
                    "CORS_ALLOWED_ORIGINS": "http://localhost:3000, https://preview.ruumivo.example",
                },
                clear=True,
            ):
                settings = get_settings(env_file=env_path)

        self.assertEqual(settings.app_name, "From Dotenv")
        self.assertEqual(settings.app_port, 8200)
        self.assertEqual(settings.log_level, "DEBUG")
        self.assertEqual(
            settings.cors_allowed_origins,
            ("http://localhost:3000", "https://preview.ruumivo.example"),
        )

    def test_cors_origins_parse_json_comma_deduplicate_and_normalize_case(self) -> None:
        settings = get_settings(
            env_file=None,
            cors_allowed_origins="HTTPS://App.Ruumivo.Example, http://localhost:3000, https://app.ruumivo.example",
        )
        self.assertEqual(
            settings.cors_allowed_origins,
            ("https://app.ruumivo.example", "http://localhost:3000"),
        )

    def test_rejects_invalid_environment_port_level_and_prefix(self) -> None:
        invalid_cases: list[dict[str, object]] = [
            {"app_env": "staging"},
            {"app_port": 0},
            {"app_port": 65536},
            {"log_level": "TRACE"},
            {"api_v1_prefix": "api/v1"},
            {"api_v1_prefix": "/api/v1/"},
            {"api_v1_prefix": "/"},
            {"app_host": "http://127.0.0.1"},
            {"app_host": "bad host"},
            {"app_version": "0.1.0\nbad"},
        ]
        for kwargs in invalid_cases:
            with self.subTest(kwargs=kwargs), self.assertRaises(ValidationError):
                get_settings(env_file=None, **kwargs)

    def test_rejects_wildcard_or_malformed_cors_origins(self) -> None:
        bad_origins = [
            "*",
            "https://*.ruumivo.example",
            "https://app.ruumivo.example/",
            "https://app.ruumivo.example/path",
            "https://user:pass@app.ruumivo.example",
            "ftp://app.ruumivo.example",
            "localhost:3000",
            '["unclosed',
        ]
        for raw in bad_origins:
            with self.subTest(raw=raw), self.assertRaises(ValidationError):
                get_settings(env_file=None, cors_allowed_origins=raw)

    def test_production_rejects_unsafe_defaults_and_overrides(self) -> None:
        unsafe_prod_cases: list[dict[str, object]] = [
            # Missing explicit CORS_ALLOWED_ORIGINS
            {"app_env": "production"},
            # Empty CORS_ALLOWED_ORIGINS
            {"app_env": "production", "cors_allowed_origins": ()},
            # Insecure http origin in production
            {"app_env": "production", "cors_allowed_origins": ("http://app.ruumivo.example",)},
            # Loopback origin in production
            {"app_env": "production", "cors_allowed_origins": ("https://localhost:3000",)},
            {"app_env": "production", "cors_allowed_origins": ("https://127.0.0.1:3000",)},
            # Debug mode enabled in production
            {
                "app_env": "production",
                "app_debug": True,
                "cors_allowed_origins": ("https://app.ruumivo.example",),
            },
            # Docs explicitly enabled in production
            {
                "app_env": "production",
                "api_docs_enabled": True,
                "cors_allowed_origins": ("https://app.ruumivo.example",),
            },
        ]
        for kwargs in unsafe_prod_cases:
            with self.subTest(kwargs=kwargs), self.assertRaises(ValidationError):
                get_settings(env_file=None, **kwargs)

    def test_production_rejects_unapproved_part14_ai_and_live_test_flags(self) -> None:
        base = {
            "app_env": "production",
            "cors_allowed_origins": ("https://app.ruumivo.example",),
        }
        blocked_flags = [
            "ai_furniture_recognition_enabled",
            "ai_furniture_live_tests_enabled",
            "ai_room_customization_enabled",
            "ai_furniture_replacement_enabled",
            "ai_furniture_replacement_live_tests_enabled",
            "ai_furniture_addition_enabled",
            "ai_furniture_removal_enabled",
            "ai_furniture_edit_live_tests_enabled",
            "ai_material_customization_enabled",
            "ai_furniture_color_enabled",
            "ai_furniture_material_enabled",
            "ai_furniture_texture_enabled",
            "ai_furniture_finish_enabled",
            "ai_appearance_edit_live_tests_enabled",
            "ai_customization_live_tests_enabled",
        ]
        for flag in blocked_flags:
            with self.subTest(flag=flag), self.assertRaises(ValidationError):
                get_settings(env_file=None, **base, **{flag: True})

    def test_production_valid_config_auto_disables_docs(self) -> None:
        settings = get_settings(
            env_file=None,
            app_env="production",
            cors_allowed_origins=("https://app.ruumivo.example",),
        )
        self.assertTrue(settings.is_production)
        self.assertFalse(settings.app_debug)
        self.assertFalse(settings.api_docs_enabled)
        self.assertIsNone(settings.docs_url)
        self.assertIsNone(settings.redoc_url)
        self.assertIsNone(settings.openapi_url)

    def test_safe_summary_returns_non_secret_metadata_only(self) -> None:
        settings = get_settings(env_file=None, app_env="testing")
        summary = settings.safe_summary()
        self.assertEqual(summary["app_env"], "testing")
        self.assertIsInstance(summary["cors_allowed_origins"], list)
        self.assertFalse(summary["supabase_configured"])
        self.assertNotIn("supabase_publishable_key", summary)
        self.assertNotIn("SUPABASE_SERVICE_ROLE_KEY", str(summary))

    def test_supabase_config_validation_and_derived_issuer(self) -> None:
        settings = get_settings(
            env_file=None,
            app_env="testing",
            supabase_url="https://MyProject.supabase.co/",
            supabase_publishable_key="sb_publishable_test_key",
        )
        self.assertTrue(settings.is_supabase_configured)
        self.assertEqual(settings.supabase_url, "https://myproject.supabase.co")
        self.assertEqual(
            settings.resolved_supabase_jwt_issuer,
            "https://myproject.supabase.co/auth/v1",
        )
        self.assertEqual(
            settings.resolved_supabase_jwks_url,
            "https://myproject.supabase.co/auth/v1/.well-known/jwks.json",
        )

    def test_supabase_config_rejects_partial_keys_external_issuer_and_privileged_keys(self) -> None:
        import jwt

        service_role_jwt = jwt.encode(
            {"role": "service_role", "iss": "supabase"},
            "ephemeral-test-hmac-secret-at-least-32-bytes",
            algorithm="HS256",
        )
        invalid_supabase_cases: list[dict[str, object]] = [
            {"supabase_url": "https://example.supabase.co"},
            {"supabase_publishable_key": "sb_publishable_only"},
            {
                "supabase_url": "https://example.supabase.co",
                "supabase_publishable_key": "sb_secret_forbidden",
            },
            {
                "supabase_url": "https://example.supabase.co",
                "supabase_publishable_key": service_role_jwt,
            },
            {
                "supabase_url": "https://example.supabase.co",
                "supabase_publishable_key": "sb_publishable_ok",
                "supabase_jwt_issuer": "https://evil-issuer.example/auth/v1",
            },
            {
                "supabase_url": "https://example.supabase.co",
                "supabase_publishable_key": "sb_publishable_ok",
                "supabase_jwt_algorithms": ["none"],
            },
            {
                "supabase_url": "https://example.supabase.co",
                "supabase_publishable_key": "sb_publishable_ok",
                "supabase_jwt_algorithms": ["HS256"],
            },
            {
                "app_env": "production",
                "cors_allowed_origins": ("https://app.ruumivo.example",),
                "supabase_url": "http://localhost:54321",
                "supabase_publishable_key": "sb_publishable_ok",
            },
        ]
        for kwargs in invalid_supabase_cases:
            with self.subTest(kwargs=kwargs), self.assertRaises(ValidationError):
                get_settings(env_file=None, **kwargs)


class StructuredLoggingTests(unittest.TestCase):
    """Covers text vs JSON formatting, level filtering, sanitization, and idempotency."""

    def tearDown(self) -> None:
        configure_logging(level=logging.INFO, app_env="testing")

    def test_development_text_logging_includes_request_id_and_blocks_crlf_injection(self) -> None:
        buffer = io.StringIO()
        logger = configure_logging(level=logging.INFO, app_env="development", stream=buffer)

        token = bind_request_id("req12345")
        try:
            logger.info("User lookup\nFORGED_LEVEL=CRITICAL")
        finally:
            reset_request_id(token)

        output = buffer.getvalue().strip()
        self.assertIn("INFO", output)
        self.assertIn("env=development", output)
        self.assertIn("request_id=req12345", output)
        self.assertIn("User lookup\\nFORGED_LEVEL=CRITICAL", output)
        self.assertEqual(len(output.splitlines()), 1)

    def test_production_logging_outputs_single_line_json(self) -> None:
        buffer = io.StringIO()
        logger = configure_logging(level=logging.WARNING, app_env="production", stream=buffer)

        logger.info("Should be suppressed below WARNING threshold")
        token = bind_request_id("prodreq999")
        try:
            logger.warning("Rate threshold approaching")
        finally:
            reset_request_id(token)

        lines = buffer.getvalue().strip().splitlines()
        self.assertEqual(len(lines), 1)
        record = json.loads(lines[0])
        self.assertEqual(record["level"], "WARNING")
        self.assertEqual(record["env"], "production")
        self.assertEqual(record["request_id"], "prodreq999")
        self.assertEqual(record["message"], "Rate threshold approaching")
        self.assertIn("timestamp", record)

    def test_repeated_configure_logging_does_not_duplicate_handlers(self) -> None:
        buffer = io.StringIO()
        configure_logging(level=logging.INFO, app_env="testing", stream=io.StringIO())
        logger = configure_logging(level=logging.INFO, app_env="testing", stream=buffer)

        self.assertEqual(len(logger.handlers), 1)
        logger.info("Single emission")
        self.assertEqual(len(buffer.getvalue().strip().splitlines()), 1)


if __name__ == "__main__":
    unittest.main()
