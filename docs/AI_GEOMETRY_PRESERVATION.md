# Ruumivo — Room Geometry Preservation & Structural Consistency Engine

> **Status:** **Internal Engine Implemented (`0.1.0` — `CONDITIONAL PASS`)**
> **Implementation Scope (`PART 12.6`):** Modular geometry validation engine (`api/app/ai/geometry_preservation/`), `StructuralBaseline` & `GeneratedImageObservations` contracts, non-duplicating 1-to-1 architectural correspondence (`openings`, `wall_boundaries`, `ceiling_and_floor`, `fixed_architecture`), independent user preservation checks, technical compatibility & perspective checks (excluding SSIM/MSE pixel metrics), `StructuralDeviation` & conservative `GeometryAcceptancePolicy`, optional paired multimodal & mask contracts (`mask_and_multimodal.py`), deterministic prompt refinement advice (`prompt_refinement.py`), `ImageGenerationService` attachment hook (`AttachedGeometrySummary`), `16` synthetic scenarios ([geometry_fixtures.py](../api/tests/ai/geometry_fixtures.py)), and `12` dedicated test methods across `4` suites (`83/83` total in `api/tests/ai/`) are implemented and verified offline.
> **Blockers Keeping Live Real-Image Calibration Pending:** Stakeholder/legal approval of external providers (`PART 12.1`), external AI SDK & credentials (`PART 12.2`), live Supabase verification (`PART 11.9`), DPDP consent ledger & server storage binary downloader (`PART 12.3`), authorized `PART 12.5` real image generation PoC outputs, and stakeholder calibration of scoring weights (`requires_stakeholder_calibration=True`) remain pending. Zero paid AI calls or real-image comparisons ran during `PART 12.6`.

---

## 1. Architecture Overview (`api/app/ai/geometry_preservation/`)

Built strictly within existing Python `3.12`, Pydantic `2.14.4`, and `Pillow 13.0.0` dependencies (no OpenCV, PyTorch, TensorFlow, ControlNet, Diffusers, SAM, or GPU infrastructure):

- [schemas.py](../api/app/ai/geometry_preservation/schemas.py) — `GEOMETRY_VALIDATION_SCHEMA_VERSION = "1.0.0"`, `GeometryComparisonRequest`, `StructuralBaseline`, `GeneratedImageObservations`, `FeatureCorrespondenceRecord`, `TechnicalGeometryCompatibility`, `CameraPerspectiveAssessment`, `UserPreservationEvaluationItem`, `StructuralDeviation`, `GeometryEvaluationScore`, `PromptRefinementSuggestion`, `GeometryValidationResult`, `TECHNICAL_LIMITATIONS`, and `GEOMETRY_DISCLAIMER`.
- [baseline.py](../api/app/ai/geometry_preservation/baseline.py) — `build_structural_baseline()` deriving immutable openings, perimeter walls/columns/beams/alcoves, ceiling/floor boundaries, fixed utilities, uncertain observations, and separate user furniture preservation rules without altering original analysis or issuing paid AI calls.
- [technical_checks.py](../api/app/ai/geometry_preservation/technical_checks.py) — Dimension, aspect-ratio delta (`> 10%` crop warning, `> 25%` stretch failure), orientation flip checks, and perspective evidence (`is_pixel_similarity_used=False`).
- [feature_matching.py](../api/app/ai/geometry_preservation/feature_matching.py) — One-to-one structural matcher preventing duplicate feature matching, distinguishing occlusion by curtains/furniture (`occluded`) from unobstructed removal (`apparently_removed`), allowing cosmetic paint/floor/furniture changes, and isolating explicit user item retention.
- [deviation_policy.py](../api/app/ai/geometry_preservation/deviation_policy.py) — Typed `StructuralDeviation` classifier (`critical`, `major`, `minor`, `informational`, `uncertain`) prohibiting severe classifications without concrete evidence.
- [acceptance_policy.py](../api/app/ai/geometry_preservation/acceptance_policy.py) — Configurable conservative `GeometryAcceptancePolicy` (`accepted`, `review_required`, `rejected`, `not_evaluated`) ensuring unknown categories never count as passing (`unknown_treated_as_pass=False`) and enforcing critical/major overrides.
- [prompt_refinement.py](../api/app/ai/geometry_preservation/prompt_refinement.py) — Deterministic `build_geometry_refinement_suggestion()` producing non-weakening prompt adjustments requiring separate authorization (`requires_separate_authorization=True`).
- [mask_and_multimodal.py](../api/app/ai/geometry_preservation/mask_and_multimodal.py) — Dimension/polarity-strict `MaskSpecificationContract` (`validate_mask_contract_for_capability`) plus optional gated `PairedComparisonAdapter` interface & anti-injection sanitization.
- [service.py](../api/app/ai/geometry_preservation/service.py) — Stateless, worker-compatible `GeometryPreservationService`.

---

## 2. Explicit Technical Limitations (Two-Dimensional Evaluation)

1. Two-dimensional room photographs **cannot** establish physical dimensions (`sqft`, ceiling height), camera intrinsics/extrinsics calibration, verified 3D geometry, structural load capacity, hidden plumbing/electrical lines, construction feasibility, or physical furniture clearances.
2. This engine evaluates **visual structural consistency** and **image-relative feature correspondence**, not architectural accuracy or pixel-level MSE/SSIM equivalence.
3. Matching aspect ratios alone do not verify unchanged camera perspective; aspect/dimension checks serve purely as supporting technical evidence alongside structural correspondence.
4. Prompt directives and text constraints alone do **not** guarantee pixel-exact structural geometry from generative image models.

---

## 3. Comparison Rules, Scoring & Acceptance Policy

### 3.1 Structural vs. Cosmetic Boundary
- **Rejected When Confirmed Unobstructed Deviations Exist (`critical` / `major`):** Added unsupported windows/doors, removed visible unobstructed doors/windows, opposite-wall opening relocations, removed structural columns/beams, altered ceiling structure (`flat` -> `sloped`), flipped portrait/landscape orientation, >25% aspect stretching, material layout shifts, or relocated fixed kitchen/bathroom utilities.
- **Routed for Review (`review_required`) on Occlusion / Low Coverage / Uncertainty:** Openings covered by curtains or bookshelves (`occluded`), heavily occluded frames, ambiguous counts, or `evidence_coverage < min_required_evidence_coverage` (`0.60` default) NEVER auto-accept.
- **Honest Unavailability (`not_evaluated`):** Missing generated semantic analysis yields `technical_only` / `not_evaluated` — original room analysis is NEVER echoed back as a passing comparison.
- **Permitted Cosmetics:** Replaced movable sofas/chairs/rugs/lighting, wall color paint changes, floor material appearance updates (`tile` -> `wood_like`), and minor resolution scaling at matching aspect ratios pass cleanly.
- **User Preservation Preferences:** Evaluated independently via `user_preference_consistency` (`preserved`, `replaced_or_missing`, `occluded`, `uncertain`, `not_evaluated`). Missing movable user furniture does not masquerade as architectural wall/opening failure unless `require_manual_review_on_preference_mismatch=True`.

### 3.2 Illustrative Proposed Evaluation Weights (`Requires Calibration`)
| Category | Proposed Weight | Scope |
| :--- | :---: | :--- |
| `openings` | `0.25` | Visible doors, windows, archways, balcony openings, unsupported additions |
| `wall_boundaries` | `0.25` | Perimeter walls, corners, alcoves, room layout consistency |
| `camera_perspective` | `0.20` | Orientation, aspect compatibility, crop/stretch signals, viewpoint cues |
| `ceiling_and_floor` | `0.15` | Structural ceiling shape, visible beams, floor plane boundaries (cosmetic finishes allowed) |
| `fixed_architecture` | `0.15` | Columns, beams, staircases, fixed cabinetry, permanent kitchen/bathroom wet utilities |

*Scores normalize strictly over evaluated categories (`unknown_treated_as_pass=False`) and cannot produce `accepted` when `critical`/`major` deviations exist or `evidence_coverage < 0.60`.*

---

## 4. Generation Integration, Masks & Optional Multimodal Comparison

- **`ImageGenerationService` Hook:** Accepts optional `geometry_service` and evaluates only technically valid generated outputs (`generation_result.status == "succeeded"`). Attaches `AttachedGeometrySummary`, `geometry_validation_status`, and `structural_review_status` cleanly while preserving billable outputs even when rejected (zero automatic regeneration loops).
- **Mask-Based Editing Compatibility:** `validate_mask_contract_for_capability()` checks `ModelCapabilitySpec.supports_mask_editing` (`False` for proposed `gemini-3.1-flash-image`; candidate `True` for `gpt-image-2.5-*`), validates exact pixel dimensions & transposed orientation, rejects implicit mask polarity ambiguity (`explicit_provider_spec_required`), and prohibits unreliable auto-generated masks.
- **Optional Paired Multimodal Adapter:** Requires explicit `allow_multimodal_comparison=True`, `AI_ENABLED=true`, verified `ModelCapabilitySpec.supports_multi_image_comparison=True` (`False` by default), DPDP consent, explicit `GenerationSpendingAuthorization`, single-attempt bounded execution, anti-injection sanitization (`sanitize_untrusted_observations`), and duplicate paid `idempotency_key` blocking.

---

## 5. Research Roadmap: Future Depth, Edge & Spatial Conditioning (NOT Implemented)

> **Important:** None of the computer-vision models, weights, or GPU pipelines below are installed or implemented in Ruumivo. They are documented strictly for future Phase B/C research if controlled PoC results demonstrate insufficient geometric retention from reference-image prompting alone:

| Technique | Geometry Benefits | Technical Limitations | Provider Compatibility | Extra Dependencies & Infra | Privacy & Complexity |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Monocular Depth Estimation** (e.g., Depth Anything class) | Preserves global room depth planes and foreground/background wall scaling | Scale ambiguity on mirrors/glass; weak crisp edge fidelity on mullion bars | Requires explicit depth-map endpoint support (`supports_depth_or_edge_conditioning=True`; currently unavailable on hosted Vertex/OpenAI chat-image APIs) | PyTorch / ONNX Runtime + GPU/CPU inference worker (~2–8 GB model weights) | Processes room pixels inside Ruumivo compute/GPU VPC (or approved self-hosted enclave); **High complexity** |
| **Edge / Canny Maps** | Crisp architectural line locking for windows, door frames, ceiling cornices | Can over-constrain movable furniture silhouettes if interior edges are not masked | Supported by structural control APIs (`stability-control-structure`, self-hosted ControlNet; note BFL `FLUX.1 Canny` deprecated) | Lightweight OpenCV/Canny or dedicated endpoint; no GPU needed if hosted API | Edge map contains silhouette only if extracted locally before external API call; **Medium complexity** |
| **Architectural Semantic Segmentation** | Isolates walls, ceiling, floor, windows, doors cleanly for mask preservation & occlusion differentiation | Boundary jitter behind thin curtains or sheer glass | Pairs cleanly with alpha-mask endpoints (`gpt-image-2.5-*` `mask`) | PyTorch / SegFormer / SAM-class weights on CPU/GPU worker | Runs on Ruumivo infra (no extra third-party leakage) if self-hosted; **High complexity** |
| **Line & Vanishing-Point Detection** | Detects warped vertical door jambs and tilted horizons without LLM calls | Noisy on minimalist textureless white rooms or cluttered scenes | Pure pre/post verification metric independent of image generator | OpenCV Hough/LSD or geometric VP estimator (CPU) | Local image processing only; **Medium complexity** |
| **Camera Pose Estimation** | Quantifies 3D camera shift across before/after pairs | Monocular pairs with drastically changed furniture yield noisy keypoint matches (SIFT/SuperPoint fails on replaced objects) | Verification stage only | Keypoint matching (SuperPoint/LightGlue) + RANSAC solver | Local compute; **High complexity (fragile on style-swapped furniture)** |
| **Spatial Conditioning Models (ControlNet / IP-Adapter)** | Highest geometric structural fidelity | Highest inference latency, weight/license governance, & DevOps maintenance | Self-hosted `Diffusers` / `ComfyUI` clusters only (`REJECTED for MVP`) | Dedicated GPU cluster (A10G/L4/H100), weight registry, autoscaling | Full VPC isolation possible; **Very High complexity & fixed GPU burn** |

---

## 6. Security, Privacy, Worker Compatibility & Evaluation Status

- **Authorization & Privacy:** Rejects cross-tenant access (`ProjectNotFoundError`), mismatched rooms (`RoomNotFoundError`), archived projects (`ProjectStateConflictError`), mismatched photo hashes (`ImageStateConflictError`), and missing DPDP consent before paid calls. Logs on `ruumivo.api.ai.geometry_preservation` record metadata/metrics only (never raw photos, prompts, signed URLs, or secrets).
- **Worker Compatibility:** Verified inside synchronous `asyncio.Runner()` without browser/session dependencies or public HTTP endpoints.
- **Controlled Live Evaluation:** **Blocked (`not_evaluated` on real room pairs)** pending `PART 12.1` provider approval, credentials, `PART 11.9` Supabase readiness, and authorized `PART 12.5` generated outputs.
