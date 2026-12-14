"""Isolated standard-library tests for Ruumivo FastAPI initialization and /api/v1/health."""

import asyncio
import json
import os
import unittest
from typing import Any

from fastapi import FastAPI

from app.main import APP_DESCRIPTION, APP_TITLE, APP_VERSION, create_application


async def _invoke_asgi(
    asgi_app: FastAPI,
    method: str,
    path: str,
) -> tuple[int, dict[str, str], bytes]:
    """Invokes an ASGI application cleanly through Starlette/FastAPI without HTTPX or network sockets."""
    scope: dict[str, Any] = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode("ascii"),
        "query_string": b"",
        "root_path": "",
        "headers": [(b"host", b"127.0.0.1:8000")],
        "client": ("127.0.0.1", 0),
        "server": ("127.0.0.1", 8000),
    }

    sent_messages: list[dict[str, Any]] = []
    request_sent = False

    async def receive() -> dict[str, Any]:
        nonlocal request_sent
        if not request_sent:
            request_sent = True
            return {"type": "http.request", "body": b"", "more_body": False}
        return {"type": "http.disconnect"}

    async def send(message: dict[str, Any]) -> None:
        sent_messages.append(message)

    await asgi_app(scope, receive, send)

    status_code = 500
    response_headers: dict[str, str] = {}
    body_chunks: list[bytes] = []

    for message in sent_messages:
        msg_type = message["type"]
        if msg_type == "http.response.start":
            status_code = int(message["status"])
            response_headers = {
                k.decode("latin-1").lower(): v.decode("latin-1")
                for k, v in message.get("headers", [])
            }
        elif msg_type == "http.response.body":
            body_chunks.append(message.get("body", b""))

    return status_code, response_headers, b"".join(body_chunks)


async def _run_lifespan(asgi_app: FastAPI) -> None:
    """Verifies FastAPI lifespan startup and shutdown without external credentials."""
    async with asgi_app.router.lifespan_context(asgi_app):
        return None


class HealthEndpointTests(unittest.TestCase):
    """Covers initialization, liveness response, routing rules, OpenAPI, and isolation."""

    def setUp(self) -> None:
        self.app = create_application()

    def test_application_metadata_and_security_defaults(self) -> None:
        self.assertEqual(self.app.title, APP_TITLE)
        self.assertEqual(self.app.description, APP_DESCRIPTION)
        self.assertEqual(self.app.version, APP_VERSION)
        self.assertFalse(self.app.debug)

        middleware_classes = [m.cls.__name__ for m in self.app.user_middleware]
        self.assertNotIn("CORSMiddleware", middleware_classes)

    def test_lifespan_succeeds_without_external_service_env_vars(self) -> None:
        removed: dict[str, str] = {}
        for key in (
            "SUPABASE_URL",
            "SUPABASE_SERVICE_ROLE_KEY",
            "REDIS_URL",
            "OPENAI_API_KEY",
        ):
            if key in os.environ:
                removed[key] = os.environ.pop(key)

        try:
            asyncio.run(_run_lifespan(self.app))
        finally:
            os.environ.update(removed)

    def test_health_endpoint_returns_expected_payload(self) -> None:
        status_code, headers, raw_body = asyncio.run(
            _invoke_asgi(self.app, "GET", "/api/v1/health")
        )
        self.assertEqual(status_code, 200)
        self.assertEqual(headers.get("content-type"), "application/json")

        payload = json.loads(raw_body.decode("utf-8"))
        self.assertEqual(
            payload,
            {
                "status": "ok",
                "service": "ruumivo-api",
                "version": "0.1.0",
            },
        )

    def test_unversioned_and_unknown_routes_return_404(self) -> None:
        root_health_status, _, _ = asyncio.run(_invoke_asgi(self.app, "GET", "/health"))
        self.assertEqual(root_health_status, 404)

        unknown_v1_status, _, _ = asyncio.run(
            _invoke_asgi(self.app, "GET", "/api/v1/nonexistent")
        )
        self.assertEqual(unknown_v1_status, 404)

    def test_unsupported_http_methods_return_405(self) -> None:
        for method in ("POST", "PUT", "DELETE"):
            status_code, _, _ = asyncio.run(
                _invoke_asgi(self.app, method, "/api/v1/health")
            )
            self.assertEqual(status_code, 405)

    def test_openapi_schema_and_dev_docs_routes(self) -> None:
        schema = self.app.openapi()
        self.assertEqual(schema["info"]["title"], "Ruumivo API")
        self.assertEqual(schema["info"]["version"], "0.1.0")
        self.assertIn("/api/v1/health", schema["paths"])
        self.assertIn("200", schema["paths"]["/api/v1/health"]["get"]["responses"])
        self.assertIn("HealthResponse", schema["components"]["schemas"])

        openapi_status, _, openapi_body = asyncio.run(
            _invoke_asgi(self.app, "GET", "/openapi.json")
        )
        self.assertEqual(openapi_status, 200)
        parsed_openapi = json.loads(openapi_body.decode("utf-8"))
        self.assertIn("/api/v1/health", parsed_openapi["paths"])

        docs_status, _, _ = asyncio.run(_invoke_asgi(self.app, "GET", "/docs"))
        redoc_status, _, _ = asyncio.run(_invoke_asgi(self.app, "GET", "/redoc"))
        self.assertEqual(docs_status, 200)
        self.assertEqual(redoc_status, 200)


if __name__ == "__main__":
    unittest.main()
