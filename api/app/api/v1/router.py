"""Version 1 API router registering modular feature endpoints."""

from fastapi import APIRouter

from app.api.v1.endpoints import health

api_v1_router = APIRouter(prefix="/api/v1")
api_v1_router.include_router(health.router)
