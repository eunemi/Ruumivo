"""Version 1 API router registering modular feature endpoints."""

from fastapi import APIRouter

from app.api.v1.endpoints import (
    admin,
    admin_categories,
    admin_media,
    admin_products,
    ai_usage,
    auth,
    catalogue_media,
    designs,
    generations,
    health,
    jobs,
    projects,
    room_images,
    rooms,
)


def create_api_v1_router() -> APIRouter:
    """Builds the version 1 API router without hardcoding environment mount prefix."""
    router = APIRouter()
    router.include_router(health.router)
    router.include_router(auth.router)
    router.include_router(projects.router)
    router.include_router(rooms.router)
    router.include_router(room_images.router)
    router.include_router(jobs.router)
    router.include_router(generations.router)
    router.include_router(designs.router)
    router.include_router(ai_usage.router)
    router.include_router(admin.router)
    router.include_router(admin_categories.router)
    router.include_router(admin_products.router)
    router.include_router(admin_media.router)
    router.include_router(catalogue_media.router)
    return router


api_v1_router = create_api_v1_router()
