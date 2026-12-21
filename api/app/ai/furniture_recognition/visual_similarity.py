"""Provider-neutral future visual similarity interfaces (PART 13.12).

Zero image-embedding models, PyTorch, CLIP, OpenCV, or pgvector extensions are
installed, enabled, or called here. Attribute-based matching MUST NOT be described
as image embedding similarity.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol
from uuid import UUID


class VisualSimilarityNotApprovedError(RuntimeError):
    """Raised when visual embedding similarity is requested before approval."""


@dataclass(frozen=True, slots=True)
class EmbeddingVectorResult:
    provider: str
    model: str
    dimensions: int
    vector: tuple[float, ...]


class FurnitureEmbeddingProvider(Protocol):
    def embed_image_bytes(self, image_bytes: bytes, *, content_type: str) -> EmbeddingVectorResult: ...


class CatalogueImageEmbeddingService(Protocol):
    async def get_or_compute_product_embedding(
        self, product_id: UUID, variant_id: UUID | None
    ) -> EmbeddingVectorResult | None: ...


class VisualSimilarityService(Protocol):
    async def rank_by_visual_similarity(
        self, *, crop_bytes: bytes, candidate_product_ids: list[UUID], limit: int = 5
    ) -> list[tuple[UUID, float]]: ...


class DisabledVisualSimilarityService:
    """Fail-closed default until an embedding model and pgvector decision are approved."""

    async def rank_by_visual_similarity(
        self, *, crop_bytes: bytes, candidate_product_ids: list[UUID], limit: int = 5
    ) -> list[tuple[UUID, float]]:
        _ = crop_bytes, candidate_product_ids, limit
        raise VisualSimilarityNotApprovedError(
            "Visual embedding similarity and pgvector are not approved or enabled. "
            "Using attribute-based catalogue matching baseline only."
        )
