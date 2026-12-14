"""Health-check endpoint for verifying FastAPI process liveness without external dependencies."""

from typing import Literal

from fastapi import APIRouter, status
from pydantic import BaseModel, ConfigDict, Field

SERVICE_NAME = "ruumivo-api"
API_VERSION = "0.1.0"

router = APIRouter(tags=["health"])


class HealthResponse(BaseModel):
    """Typed liveness response contract for GET /api/v1/health."""

    model_config = ConfigDict(frozen=True)

    status: Literal["ok"] = Field(
        default="ok",
        description="Process liveness indicator ('ok' when FastAPI responds normally).",
    )
    service: str = Field(
        default=SERVICE_NAME,
        description="Ruumivo backend service identifier.",
    )
    version: str = Field(
        default=API_VERSION,
        description="Current API version.",
    )


@router.get(
    "/health",
    response_model=HealthResponse,
    status_code=status.HTTP_200_OK,
    summary="Service liveness check",
    description=(
        "Returns HTTP 200 when the FastAPI application process is responsive. "
        "Does not check Supabase, Redis, or external AI providers."
    ),
)
async def get_health() -> HealthResponse:
    """Returns minimal unauthenticated process liveness metadata without network or DB calls."""
    return HealthResponse()
