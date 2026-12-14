"""ASGI middleware assigning an isolated UUID4 correlation ID to each HTTP request."""

from contextvars import ContextVar, Token
import uuid

from starlette.types import ASGIApp, Message, Receive, Scope, Send

REQUEST_ID_HEADER = b"x-request-id"
REQUEST_ID_STATE_KEY = "request_id"
DEFAULT_REQUEST_ID = "-"

_request_id_ctx: ContextVar[str] = ContextVar(
    "ruumivo_request_id",
    default=DEFAULT_REQUEST_ID,
)


def get_current_request_id() -> str:
    """Returns the current request correlation identifier or '-' outside a request."""
    return _request_id_ctx.get()


def bind_request_id(request_id: str) -> Token[str]:
    """Binds a request identifier into the active context and returns its reset token."""
    return _request_id_ctx.set(request_id)


def reset_request_id(token: Token[str]) -> None:
    """Restores the previous request identifier context."""
    _request_id_ctx.reset(token)


class RequestIdMiddleware:
    """Pure ASGI middleware generating a fresh UUID4 X-Request-ID per HTTP request.

    External X-Request-ID request headers are intentionally ignored to prevent log
    injection and spoofing across untrusted client requests.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = uuid.uuid4().hex
        token = bind_request_id(request_id)
        state = scope.setdefault("state", {})
        state[REQUEST_ID_STATE_KEY] = request_id

        async def send_with_request_id(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = [
                    (name, value)
                    for name, value in message.get("headers", [])
                    if name.lower() != REQUEST_ID_HEADER
                ]
                headers.append((REQUEST_ID_HEADER, request_id.encode("ascii")))
                message["headers"] = headers
            await send(message)

        try:
            await self.app(scope, receive, send_with_request_id)
        finally:
            reset_request_id(token)
