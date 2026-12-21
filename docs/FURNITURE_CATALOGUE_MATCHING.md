# Furniture Catalogue Matching (`PART 13.12`)

> **Status:** `CONDITIONAL PASS` — Deterministic attribute-based matching, ranking, composite-FK match schema, disabled visual similarity interfaces, API routes, frontend discovery UI, and offline tests are prepared. **No image-embedding model or `pgvector` extension is enabled.** Live matching API execution fails closed (`AI_FURNITURE_MATCHING_DISABLED=503`) until `AI_FURNITURE_MATCHING_ENABLED=true` and live database wiring are completed.

## 1. Visual Similarity & `pgvector` Status
- Defined provider-neutral protocols in [visual_similarity.py](file:///home/rudra/Music/arya%20yadav%20project/api/app/ai/furniture_recognition/visual_similarity.py): `FurnitureEmbeddingProvider`, `CatalogueImageEmbeddingService`, `VisualSimilarityService`.
- Default runtime implementation: `DisabledVisualSimilarityService`, which raises `VisualSimilarityNotApprovedError`.
- `pgvector` is **not enabled**, and no embedding weights or external similarity services are installed. UI copy and API `classification_note` explicitly state that matches use attribute-based deterministic ranking — **not** exact product identification or visual embedding similarity.

## 2. Candidate Eligibility & Retrieval
Implemented in `CatalogueCandidateService` ([services.py](file:///home/rudra/Music/arya%20yadav%20project/api/app/ai/furniture_recognition/services.py)), reusing `_Snapshot` and `collect_active_descendant_ids` from [public_catalogue.py](file:///home/rudra/Music/arya%20yadav%20project/api/app/services/public_catalogue.py):
- Hard gate: `category_id=None` or inactive categories return `[]` (no forced unrelated matches).
- Includes active descendant subcategories under the matched category.
- Inherits `public_catalogue` eligibility rules: published products only, active ancestors, active variants/brands/retailers, approved-rights ready media, and verified-domain offers.
- Bounded by `ai_furniture_max_candidates=50`.

## 3. Initial Deterministic Ranking Weights & Evidence Coverage
`RANKING_POLICY_VERSION = "rank-v1.0.0"` uses proposed initial engineering weights (sum = `1.00`; **not empirically calibrated on real user clicks or room sets**):

| Factor | Weight | Basis |
| --- | --- | --- |
| `color` | `0.20` | Variant `color_name` compared against detected `dominant_colors` |
| `material_finish` | `0.20` | Product & variant public attributes vs detected material/finish cues |
| `shape` | `0.20` | Product name, short description, and attribute text vs detected shape |
| `style` | `0.15` | Linked style slugs vs detected/preferred style slugs |
| `budget` | `0.15` | Same-variant, same-currency eligible offer price vs `max_budget` |
| `availability` | `0.10` | Fresh `in_stock`/`preorder` observation (`0.3×` credit if stale) |

- **Evidence coverage** is tracked separately from `compatibility_score`. Missing attributes never yield `strong_candidate`:
  - `evidence_coverage < 0.3500` → `insufficient_evidence`
  - `compatibility_score >= 0.6500` and `evidence_coverage >= 0.6000` → `strong_candidate`
  - `compatibility_score >= 0.4000` → `similar_candidate`
  - otherwise → `alternative_candidate`
- **Strict budget & currency safety:** Only offers belonging to the exact candidate `variant_id` and requested `currency` are considered. If `max_budget` is specified and the offer exceeds it, that variant is excluded (no cross-currency mixing).
- **Canonical deduplication:** `FurnitureMatchRankingService` retains only the highest-ranked variant per canonical `product_id`, capped at `ai_furniture_max_matches=5`.
- **Paid vs. free separation:** `POST /api/v1/designs/{design_id}/furniture-matches/refresh` re-ranks existing detections against updated catalogue/offer/budget inputs via `refresh_matches_only()` without invoking any vision detector.

## 4. Relational Integrity & RLS
In [20261220000900_ai_furniture_recognition_and_matching.sql](file:///home/rudra/Music/arya%20yadav%20project/supabase/migrations/20261220000900_ai_furniture_recognition_and_matching.sql):
- Adds unique constraint `uq_furniture_offer_id_variant` on `public.furniture_retailer_offers(id, variant_id)`.
- `public.furniture_catalogue_matches` enforces:
  - `fcm_variant_belongs_to_product`: composite FK `(variant_id, product_id)` → `furniture_product_variants(id, product_id)`
  - `fcm_offer_belongs_to_variant`: composite FK `(retailer_offer_id, variant_id)` → `furniture_retailer_offers(id, variant_id) ON DELETE SET NULL (retailer_offer_id)` (PostgreSQL 15+ column-list syntax so deleting an offer preserves `variant_id NOT NULL`).
- Owner-scoped `SELECT` RLS via `recognized_furniture_objects` → `furniture_recognition_runs.user_id = auth.uid()`.

## 5. Authenticated Endpoints & Frontend UI
- FastAPI router: [furniture_recognition.py](file:///home/rudra/Music/arya%20yadav%20project/api/app/api/v1/endpoints/furniture_recognition.py) (`Cache-Control: private, no-store` on all responses):
  - `POST /api/v1/designs/{design_id}/furniture-recognition` (`202`, `503` disabled, `400 CONSENT_REQUIRED`)
  - `GET /api/v1/designs/{design_id}/furniture-recognition`
  - `GET /api/v1/designs/{design_id}/furniture-objects`
  - `GET /api/v1/designs/{design_id}/furniture-objects/{object_id}/matches`
  - `POST /api/v1/designs/{design_id}/furniture-matches/refresh` (`503` when `ai_furniture_matching_enabled=False`)
- Next.js CSRF-guarded proxies under `web/src/app/api/designer/designs/[designId]/*` forward server-side via `forwardToFastApi` with UUID and `objectId` validation.
- UI component: [discover-furniture-section.tsx](file:///home/rudra/Music/arya%20yadav%20project/web/src/components/designer/discover-furniture-section.tsx), embedded in [design-detail-client.tsx](file:///home/rudra/Music/arya%20yadav%20project/web/src/components/designer/comparison/design-detail-client.tsx). Reuses `FurnitureProductCard` and `ProductPreviewDialog`; displays honest non-exact labels (`"Similar products"`, `"Catalogue alternatives"`, `"Within your selected budget"`) without fake similarity percentages.
- **Deferred:** Interactive image hotspots, pinned product overlays, and shoppable room boards belong to `PART 13.13`.

## 6. Evaluation Limitations
- Verified via offline unit tests using synthetic catalogue snapshots and fake detectors/backends. No live PostgreSQL composite-FK execution, signed Storage image retrieval, or real-world relevance benchmarking has been performed yet.
