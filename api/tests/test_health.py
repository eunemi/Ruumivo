"""Tests for FastAPI initialization, health liveness endpoint, and docs visibility."""

import asyncio
import json
import os
import unittest
from unittest.mock import patch
import uuid

from app.core.config import get_settings
from app.main import APP_DESCRIPTION, APP_TITLE, APP_VERSION, create_application
from tests.asgi_helpers import invoke_asgi, run_lifespan


class HealthEndpointTests(unittest.TestCase):
    """Verifies app metadata, configured routes, OpenAPI docs gating, and liveness checks."""

    def setUp(self) -> None:
        self.settings = get_settings(env_file=None, app_env="testing")
        self.app = create_application(self.settings)

    def test_application_metadata_and_middleware_setup(self) -> None:
        self.assertEqual(self.app.title, APP_TITLE)
        self.assertEqual(self.app.description, APP_DESCRIPTION)
        self.assertEqual(self.app.version, APP_VERSION)
        self.assertFalse(self.app.debug)

        middleware_classes = [m.cls.__name__ for m in self.app.user_middleware]
        self.assertIn("RequestIdMiddleware", middleware_classes)
        self.assertIn("CORSMiddleware", middleware_classes)

    def test_lifespan_succeeds_without_external_service_env_vars(self) -> None:
        stripped_env = {
            k: v
            for k, v in os.environ.items()
            if k
            not in {
                "SUPABASE_URL",
                "SUPABASE_SERVICE_ROLE_KEY",
                "REDIS_URL",
                "OPENAI_API_KEY",
            }
        }
        with patch.dict(os.environ, stripped_env, clear=True):
            asyncio.run(run_lifespan(self.app))

    def test_health_endpoint_returns_expected_payload_and_request_id(self) -> None:
        status_code, headers, raw_body = asyncio.run(
            invoke_asgi(self.app, "GET", "/api/v1/health")
        )
        self.assertEqual(status_code, 200)
        self.assertEqual(headers.get("content-type"), "application/json")

        request_id = headers.get("x-request-id")
        self.assertIsNotNone(request_id)
        parsed_uuid = uuid.UUID(request_id)
        self.assertEqual(parsed_uuid.version, 4)

        payload = json.loads(raw_body.decode("utf-8"))
        self.assertEqual(
            payload,
            {
                "status": "ok",
                "service": "ruumivo-api",
                "version": "0.1.0",
            },
        )

    def test_custom_version_and_api_prefix_reflected_in_routes(self) -> None:
        custom_settings = get_settings(
            env_file=None,
            app_env="testing",
            app_version="0.2.0-rc1",
            api_v1_prefix="/api/custom-v1",
        )
        custom_app = create_application(custom_settings)

        status_code, _, raw_body = asyncio.run(
            invoke_asgi(custom_app, "GET", "/api/custom-v1/health")
        )
        self.assertEqual(status_code, 200)
        self.assertEqual(
            json.loads(raw_body.decode("utf-8"))["version"],
            "0.2.0-rc1",
        )

        old_status, _, _ = asyncio.run(invoke_asgi(custom_app, "GET", "/api/v1/health"))
        self.assertEqual(old_status, 404)

    def test_openapi_schema_and_docs_enabled_in_development_and_testing(self) -> None:
        schema = self.app.openapi()
        self.assertEqual(schema["info"]["title"], "Ruumivo API")
        self.assertEqual(schema["info"]["version"], "0.1.0")
        self.assertIn("/api/v1/health", schema["paths"])
        self.assertIn("HealthResponse", schema["components"]["schemas"])

        for doc_path in ("/openapi.json", "/docs", "/redoc"):
            status_code, _, _ = asyncio.run(invoke_asgi(self.app, "GET", doc_path))
            self.assertEqual(status_code, 200)

    def test_production_disables_openapi_and_interactive_docs(self) -> None:
        prod_settings = get_settings(
            env_file=None,
            app_env="production",
            cors_allowed_origins=("https://ruumivo.example",),
        )
        prod_app = create_application(prod_settings)

        self.assertIsNone(prod_app.docs_url)
        self.assertIsNone(prod_app.redoc_url)
        self.assertIsNone(prod_app.openapi_url)

        for doc_path in ("/openapi.json", "/docs", "/redoc"):
            status_code, _, raw_body = asyncio.run(invoke_asgi(prod_app, "GET", doc_path))
            self.assertEqual(status_code, 404)
            payload = json.loads(raw_body.decode("utf-8"))
            self.assertEqual(payload["error"]["code"], "not_found")

        health_status, _, _ = asyncio.run(invoke_asgi(prod_app, "GET", "/api/v1/health"))
        self.assertEqual(health_status, 200)


if __name__ == "__main__":
    unittest.main()
