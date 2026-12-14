"""Shared ASGI test invocation utilities using Python standard library only."""

from typing import Any

from fastapi import FastAPI


async def invoke_asgi(
    asgi_app: FastAPI,
    method: str,
    path: str,
    *,
    headers: list[tuple[str, str]] | None = None,
    query_string: str = "",
    body: bytes = b"",
    raise_server_exceptions: bool = True,
) -> tuple[int, dict[str, str], bytes]:
    """Invokes an ASGI application cleanly through FastAPI without external HTTP clients."""
    encoded_headers: list[tuple[bytes, bytes]] = [(b"host", b"127.0.0.1:8000")]
    if headers:
        encoded_headers.extend(
            (name.lower().encode("latin-1"), value.encode("latin-1"))
            for name, value in headers
        )

    scope: dict[str, Any] = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode("ascii"),
        "query_string": query_string.encode("ascii"),
        "root_path": "",
        "headers": encoded_headers,
        "client": ("127.0.0.1", 0),
        "server": ("127.0.0.1", 8000),
    }

    sent_messages: list[dict[str, Any]] = []
    request_sent = False

    async def receive() -> dict[str, Any]:
        nonlocal request_sent
        if not request_sent:
            request_sent = True
            return {"type": "http.request", "body": body, "more_body": False}
        return {"type": "http.disconnect"}

    async def send(message: dict[str, Any]) -> None:
        sent_messages.append(message)

    try:
        await asgi_app(scope, receive, send)
    except Exception:
        if raise_server_exceptions or not sent_messages:
            raise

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


async def run_lifespan(asgi_app: FastAPI) -> None:
    """Runs FastAPI lifespan startup and shutdown handlers."""
    async with asgi_app.router.lifespan_context(asgi_app):
        return None
