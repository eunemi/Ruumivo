# Room Customization Architecture (`PART 14.1`)

> **Status:** `CONDITIONAL PASS` — Architecture, database migration SQL, typed operation contracts, capability matrix, session/revision APIs, minimal protected `/customize` workspace, and offline tests are implemented. **All 8 AI editing operations remain DISABLED** (`supported_by_approved_provider=False` and fail-closed `ai_*` flags) pending external editing provider approval, mask-editing verification, spending authorization, and live PostgreSQL/Storage wiring.

## 1. Modular Pipeline
```text
Authorized Generated Design -> Customization Session -> Furniture Selection
  -> Edit Request -> Validation -> Spending Authorization -> Background Execution
  -> Image Validation -> Geometry Evaluation -> New Design Revision
```

## 2. Service Boundaries ([services.py](file:///home/rudra/Music/arya%20yadav%20project/api/app/ai/customization/services.py))
- `RoomCustomizationService`: Facade coordinating session & orchestrator services.
- `CustomizationSessionService`: Session creation/reuse, OCC active-revision switching, safe archival.
- `FurnitureSelectionService`: Target object membership boundary (full interactive UI deferred to `PART 14.2`).
- `DesignEditRequestService`: Prepares strictly typed, SHA-256 fingerprinted edit requests.
- `CustomizationValidationService`: Enforces config flags, provider capability matrix, and explicit consent.
- `DesignRevisionService`: Enforces immutable branching lineage and cycle detection.
- `CustomizationOrchestrator`: Future async edit dispatcher (raises `503` fail-closed in `PART 14.1`).

## 3. Operation Types & Provider Capability Registry ([contracts.py](file:///home/rudra/Music/arya%20yadav%20project/api/app/ai/customization/contracts.py))
All 8 operations (`replace_furniture`, `add_furniture`, `remove_furniture`, `change_color`, `change_material`, `change_finish`, `adjust_furniture_placement`, `adjust_decor`) default to `supported_by_approved_provider=False` and `requires_mask_editing=True`.
- Zero unverified claims of precise object editing, mask editing, furniture placement, or material replacement.
- Mandatory architectural locks embedded in every canonical parameter payload: `room_layout`, `walls`, `doors`, `windows`, `ceiling`, `flooring_geometry`, `fixed_utilities`, `camera_perspective`.

## 4. Configuration Flags (Fail-Closed Defaults in [config.py](file:///home/rudra/Music/arya%20yadav%20project/api/app/core/config.py))
- `AI_ROOM_CUSTOMIZATION_ENABLED=false`
- `AI_FURNITURE_REPLACEMENT_ENABLED=false`
- `AI_FURNITURE_ADDITION_ENABLED=false`
- `AI_FURNITURE_REMOVAL_ENABLED=false`
- `AI_MATERIAL_CUSTOMIZATION_ENABLED=false`
- `AI_CUSTOMIZATION_LIVE_TESTS_ENABLED=false`

## 5. Future Recognition Invalidation & Refresh Policy
Recognized furniture objects and bounding boxes (`PART 13.12`) belong strictly to their analyzed immutable image. Any newly created non-initial revision sets `recognition_state = 'refresh_required'` so object coordinates from an earlier revision are **never** silently reused on edited imagery.
