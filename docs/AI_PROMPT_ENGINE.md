# Ruumivo — Interior Design Prompt Engineering Engine

> **Status:** **Deterministic Prompt Engine Implemented (`0.1.0` — `CONDITIONAL PASS`)**
> **Implementation Scope (`PART 12.4`):** Versioned preference/design-plan/prompt-package contracts (`v1.0.0`), 24 seeded style profiles grounded strictly in [supabase/seed.sql](../supabase/seed.sql), 4-tier color resolution, configurable non-pricing budget rules, 8 room-specific rulesets + kitchen/bathroom furniture filtering, immutable mandatory preservation invariants, 7-tier conflict resolution, `interior-v1.0.0` canonical templates, capability-aware formatting, anti-injection & compaction guards, reproducibility SHA-256 hashing, `15` synthetic scenarios, and `12` dedicated prompt-engine tests (`49/49` total in `api/tests/ai/`) are implemented and verified offline.
> **Blockers Keeping Live Generation Inactive:** External image-editing provider approval (`vertex_ai` / `gemini-3.1-flash-image` and `openai` / `gpt-image-2.5-*`), `PART 11.9` live PostgreSQL setup, DPDP consent ledger, and `PART 12.5` image generation worker orchestration remain pending. Zero AI image generation calls occurred during `PART 12.4`.

---

## 1. Prompt Engine Architecture (`api/app/ai/prompt_engine/`)

Built without external AI orchestration frameworks or paid LLM calls using Python `3.12` and Pydantic `2.14.4`:
- [schemas.py](../api/app/ai/prompt_engine/schemas.py) — `DesignPreferences`, `ColorPalettePreference`, `CatalogStyleRecord`, `StyleProfileDefinition`, `DesignConflict`, `DesignPlan`, `PromptSupportedOptions`, `PromptPackageProvenance`, and `GenerationPromptPackage`.
- [style_definitions.py](../api/app/ai/prompt_engine/style_definitions.py) — `SeededInteriorStyleCatalog`, `InteriorStyleCatalogSource`, and `resolve_approved_style_profile()` grounded in all **24 active catalog styles** from [supabase/seed.sql](../supabase/seed.sql).
- [color_rules.py](../api/app/ai/prompt_engine/color_rules.py) — 4-tier color precedence (`explicit_user_palette` > `approved_style_default` > `compatible_room_analysis` > `neutral_fallback`) and room-aware target mapping.
- [budget_rules.py](../api/app/ai/prompt_engine/budget_rules.py) — Configurable `BudgetGuidancePolicy` shaping visual material guidance without fabricating furniture prices or universal purchasing-power thresholds.
- [room_rules.py](../api/app/ai/prompt_engine/room_rules.py) — Visual guidelines aligned to all 8 `RoomType` entries (`living_room`, `bedroom`, `kitchen`, `dining_room`, `home_office`, `bathroom`, `balcony`, `other`).
- [preservation.py](../api/app/ai/prompt_engine/preservation.py) — Non-overridable mandatory architectural constraints cleanly separated from image observations.
- [conflicts.py](../api/app/ai/prompt_engine/conflicts.py) — Prompt injection scanner and deterministic 7-tier conflict engine (`blocking`, `resolved_by_priority`, `warning`).
- [design_plan.py](../api/app/ai/prompt_engine/design_plan.py) — Zero-LLM deterministic `DesignPlan` builder including room-type furniture compatibility filters.
- [templates/interior_v1.py](../api/app/ai/prompt_engine/templates/interior_v1.py) — Versioned 12-section canonical template (`interior-v1.0.0`).
- [formatters/base.py](../api/app/ai/prompt_engine/formatters/base.py) — Capability-driven formatter routing avoidances to `negative_prompt` only when `supports_negative_prompt=True` and otherwise inline.
- [validation.py](../api/app/ai/prompt_engine/validation.py) — Compaction without dropping mandatory preservation rules, secret/URL leakage verification, and `reproducibility_sha256`.
- [service.py](../api/app/ai/prompt_engine/service.py) — Stateless, worker-safe `InteriorPromptService`.

---

## 2. Core Design Decisions & Domain Rules

### 2.1 Approved Interior Style Catalog (`24` Seeded Slugs)
Reuses strictly the 24 active records from `public.interior_styles` (`modern-indian`, `traditional-indian`, `rajasthani`, `south-indian`, `kerala-inspired`, `contemporary-indian`, `indian-bohemian`, `scandinavian`, `japandi`, `japanese-zen`, `mediterranean`, `contemporary`, `industrial`, `mid-century-modern`, `coastal`, `rustic`, `farmhouse`, `cozy`, `dark-academia`, `cottagecore`, `earthy`, `soft-minimal`, `nature-inspired`, `warm-and-cozy`). Inactive (`is_active=false`) or unrecognized styles raise `InvalidInteriorStyleError` (`HTTP 422`).

### 2.2 Conflict Resolution Priority Order
Conflicts follow strict deterministic precedence (`conflicts.py`):
1. Security, prompt hygiene & photograph suitability (`unsuitable` photo blocks generation)
2. Mandatory architectural preservation (requests to remove windows/walls/railings or move kitchen/bathroom plumbing fail with `blocking` conflict)
3. Explicit user item preservation vs replacement (same item in `items_to_preserve` and `items_to_replace` fails with `blocking` conflict)
4. Explicit user aesthetic preferences (`color_palette` overrides style defaults -> recorded under `resolved_by_priority`)
5. Selected interior style defaults
6. Room-specific visual design guidelines (`kitchen`/`bathroom`/`home_office` incompatibility filter strips out misplaced living-room sofas/coffee tables)
7. Optional room-understanding `design_opportunities`

### 2.3 Budget Guidance & Redesign Intensity Boundaries
- **Budget:** With no configured `BudgetTierThresholds` policy for a given currency, numeric room budgets produce non-pricing `user_specified_preference` visual guidance without inventing regional cutoffs. Actual catalog price verification waits until `Phase 4`.
- **Intensity:** `light_refresh`, `balanced_makeover`, and `complete_restyle` drive domain furniture scope only. Provider `conditioning_strength` is never auto-populated unless explicitly requested and supported by `ModelCapabilitySpec`.

---

## 3. Canonical Prompt Security, Limits & Versioning

- **Untrusted Input Handling:** `scan_untrusted_preferences_security()` blocks instruction overrides (`ignore previous instructions`), secret probes, scripts, templates (`{{...}}`), and URLs fail-closed (`AIInvalidInputError`). Remaining lawful design notes stay strictly delimited inside `[UNTRUSTED_USER_STYLE_CONTEXT] ... [END_UNTRUSTED_USER_STYLE_CONTEXT]`.
- **Residual Risk Note:** Prompt-level delimiters reduce, but cannot mathematically guarantee perfect isolation against adversarial multimodal provider behavior; strict upstream validation and output checking remain mandatory.
- **Compaction Strategy (`max_prompt_chars = 6000` default):** When tightened bounds trigger compaction, optional narrative sections and `[UNTRUSTED_USER_STYLE_CONTEXT]` notes compact first. **Mandatory architectural preservation constraints are never compacted or truncated** — if a tiny limit cannot accommodate them, `AIInvalidInputError` is raised cleanly.
- **Versions & Reproducibility:** Tracks schema/template/style/formatter versions plus `reproducibility_sha256` computed over sorted canonical JSON excluding timestamps. **Identical prompt hashes do not imply deterministic pixel outputs from stochastic image models.**

---

## 4. Illustrative Synthetic Prompt Package (`Simulated Fixture Excerpt`)

> **Disclaimer:** Generated offline from synthetic fixtures (`modern_indian_living_room`) — not executed against a live image generator (`is_simulated=True`).

```text
1. TASK OBJECTIVE:
Redesign this living room photograph in an authentic Modern Indian style using a 'balanced makeover' approach while preserving the original architectural envelope and camera perspective.
...
4. COLOR PALETTE:
- Primary: #F8F6F0 (precedence=approved_style_default)
- Secondary: #C58B70, #465442
- Accent: #8A5C3A, #C7A46B
...
10. MANDATORY ARCHITECTURAL PRESERVATION:
- Preserve visible window locations, counts, proportions, and natural daylight orientation.
- Preserve visible door locations, archways, corridors, and entry frames.
- Preserve the original camera angle, horizon level, and perspective vanishing lines.
- Preserve recognizable perimeter wall positions, corners, and structural planes.
- Preserve visible ceiling geometry, soffits, beams, and permanent ceiling structure.
- Preserve visible floor plane boundaries without expanding or shrinking the footprint.
- Preserve visible fixed architectural elements such as columns, built-in alcoves, and staircases.
- Do not add unverified exterior windows, balconies, doors, or structural removals.
- Do not alter recognizable room proportions or spatial scale.
```

---

## 5. Quality Review Findings & Test Verification (`2026-12-18`)

- **Manual Prompt Quality Inspection (`contemporary_kitchen`, `modern_indian_living_room`, `user_selected_custom_palette`):** Early inspection caught four real issues resolved immediately during implementation: (1) overly broad `sk-[A-Za-z0-9_-]{8,}` leakage pattern false-positiving on `"task-lighting"`, (2) adjective-tolerant architectural violation matching (`"remove the left window"`), (3) living-room sofas/coffee tables bleeding from generic style definitions into `contemporary_kitchen` prompts, and (4) minor hex repetition in color descriptions. Visual rendering efficacy still requires future authorized image generation evaluation.
- **Automated Verification (`tests/ai/` & full repository checks):**
  - `cd api && .venv/bin/python -m unittest discover -s tests/ai -v`: **`49/49` passed (`0.894s`)** (`12` new `test_prompt_engine_*` tests + `16` room understanding tests + `21` provider foundation tests).
  - Full backend `unittest`, `uv lock --check`, `compileall`, secret/link checks, and frontend TypeScript/ESLint/`security-regression.test.mjs` (`8/8`) are documented in the completion report.
  - **Live Image Generation Calls:** **`0` calls (`$0.00`)** — intentionally excluded in `PART 12.4`.
