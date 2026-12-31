"""Version 1 API router registering modular feature endpoints."""

from fastapi import APIRouter

from app.api.v1.endpoints import (
    admin,
    admin_attributes,
    admin_brands,
    admin_categories,
    admin_imports,
    admin_media,
    admin_offers,
    admin_products,
    admin_retailers,
    ai_usage,
    auth,
    budget,
    catalogue_media,
    customization,
    designs,
    furniture_recognition,
    generations,
    health,
    jobs,
    projects,
    public_catalogue,
    public_search,
    retailer_comparison,
    room_images,
    room_workspace,
    rooms,
    shopping_lists,
    wishlists,
)


def create_api_v1_router() -> APIRouter:
    """Builds the version 1 API router without hardcoding environment mount prefix."""
    router = APIRouter()
    router.include_router(health.router)
    router.include_router(auth.router)
    router.include_router(projects.router)
    router.include_router(rooms.router)
    router.include_router(room_images.router)
    router.include_router(room_workspace.router)
    router.include_router(jobs.router)
    router.include_router(generations.router)
    router.include_router(designs.router)
    router.include_router(furniture_recognition.router)
    router.include_router(customization.router)
    router.include_router(budget.router)
    router.include_router(wishlists.router)
    router.include_router(shopping_lists.router)
    router.include_router(retailer_comparison.router)
    router.include_router(ai_usage.router)
    router.include_router(admin.router)
    router.include_router(admin_categories.router)
    router.include_router(admin_products.router)
    router.include_router(admin_media.router)
    router.include_router(admin_attributes.router)
    router.include_router(admin_offers.router)
    router.include_router(admin_brands.router)
    router.include_router(admin_retailers.router)
    router.include_router(admin_imports.router)
    router.include_router(public_catalogue.router)
    router.include_router(public_search.router)
    router.include_router(catalogue_media.router)
    return router


api_v1_router = create_api_v1_router()
