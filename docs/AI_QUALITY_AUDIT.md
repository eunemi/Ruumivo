# Ruumivo — AI Quality & Evaluation Audit (`PART 12.14`)

> **Audit Status:** **`CONDITIONAL PASS` — Offline Deterministic Contracts Verified; Genuine Paid Provider Quality Evaluation NOT EXECUTED**
> **Production Readiness:** **`NOT READY — REMEDIATION OR VERIFICATION REQUIRED`**

---

## 1. Audit Scope & Methodology

Evaluated `PART 12.1` through `PART 12.13` implementation artifacts directly against repository source code, SQL migrations, and automated tests:
- **Deterministic Contracts Tested Offline:** `RoomAnalysisService`, `InteriorPromptService`, `ImageGenerationService`, `GeometryPreservationService`, `GenerationWorkflowOrchestrator`, variation engine (`PART 12.11`), comparison engine (`PART 12.10`), and cost controls (`PART 12.13`).
- **Genuine Provider Visual Evaluation:** **NOT EVALUATED** — `0` live paid external AI calls executed (`$0.00`); no real customer photographs used; deterministic test fixtures are strictly separated from real model quality assessments.

---

## 2. Evaluation Dataset & Fixture Provenance

| Fixture Suite | Type | Coverage | Limitations |
|---|---|---|---|
| `api/tests/ai/room_understanding_fixtures.py` | Synthetic contract fixtures | Room types, lighting, ceiling/floor, obstructions, suitability | Does **not** measure real multimodal Vision accuracy |
| `api/tests/ai/prompt_engine_fixtures.py` | Synthetic scenarios (`15`) | 24 seeded Indian/international styles, budgets, palettes, conflicts | Does **not** measure rendered image aesthetics |
| `api/tests/ai/generation_fixtures.py` | Synthetic image buffers | JPEG/PNG/WebP validation, byte/pixel bounds, textured test frames | Not genuine interior photographs |
| `api/tests/ai/geometry_fixtures.py` | Synthetic geometry payloads | Doors, windows, ceilings, perspective, occlusion, rejections | Not real-world 2D vision referee evaluation |

A licensed, non-sensitive **genuine interior evaluation dataset** (covering living rooms, bedrooms, kitchens, dining rooms, home offices, bathrooms, balconies, compact Indian apartments, low-light, clutter, and obstructed layouts) remains **pending** external staging outside the public Git repository.

---

## 3. Component Audit Findings

### 3.1 Vision AI Room Understanding (`RoomAnalysisService`)
- Structured Pydantic output (`VisionRoomAnalysisOutput`), schema version `1.0.0`, explicit suitability classification (`suitable` / `limited` / `unsuitable`), pixel color extraction, mandatory preservation rules, and rejection of fabricated physical measurements are verified offline in `api/tests/ai/test_room_analysis_*.py`.
- Real multimodal accuracy percentages remain **unmeasured** (no live Vision AI execution).

### 3.2 Prompt Engineering (`InteriorPromptService` + `variations.py`)
- Grounded strictly in the 24 active slugs from `supabase/seed.sql`.
- Deterministic 12-section `interior-v1.0.0` template + Section 13 `same_style` variation directives (`balanced_signature`, `warm_tactile`, `sculptural_minimal`, `layered_editorial`).
- Mandatory architectural preservation rules are protected from compaction and user-note overrides; qualitative budget guidance avoids fabricated pricing; unsupported provider parameters (e.g. arbitrary `seed` / creativity knobs) are rejected.

### 3.3 Geometry Preservation (`GeometryPreservationService`)
- Evaluates 5 canonical backend categories (`openings`, `wall_boundaries`, `camera_perspective`, `ceiling_and_floor`, `fixed_architecture`).
- **Fail-Safe Default Confirmed:** When `allow_multimodal_comparison=False`, `acceptance_status` returns `not_evaluated`, routing outputs conservatively to `private_review` (`review_required`) rather than auto-publishing as `available` (verified in `test_design_variations.py`).
- Critical structural deviations trigger `rejected` regardless of visual polish; 2D visual disclaimers explicitly deny physical measurement accuracy or structural engineering certification.

### 3.4 Genuine AI Image Quality Rubric *(Proposed — Not Executed)*
| Dimension | Proposed Weight | Rating Scale | Status |
|---|---:|---|---|
| Architectural consistency | 30% | 1–5 anchored human review | **NOT EVALUATED** |
| Interior style adherence | 20% | 1–5 anchored human review | **NOT EVALUATED** |
| Photorealism | 15% | 1–5 anchored human review | **NOT EVALUATED** |
| User preference adherence | 15% | 1–5 anchored human review | **NOT EVALUATED** |
| Functional plausibility | 10% | 1–5 anchored human review | **NOT EVALUATED** |
| Visual coherence | 10% | 1–5 anchored human review | **NOT EVALUATED** |

No scores are assigned to deterministic test-provider images.
