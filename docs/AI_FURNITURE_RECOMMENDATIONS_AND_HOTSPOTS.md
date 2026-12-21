# AI Furniture Recommendations & Interactive Hotspots (`PART 13.13`)

> **Status:** `CONDITIONAL PASS` — Interactive hotspot projection, multi-view recommendation engine, server-side `Decimal` furnishing summary service, authenticated API endpoints, CSRF-guarded Next.js proxies, `<ShopYourDesignSection />` UI, and offline tests are implemented. Live recommendation execution remains **fail-closed** (`503 AI_FURNITURE_MATCHING_DISABLED`) until `PART 13.12` provider approval, live PostgreSQL/Storage wiring, and mandatory integration/RLS tests run against real infrastructure.

## 1. Shop Your Design Architecture
Integrated into the existing protected design detail route ([page.tsx](file:///home/rudra/Music/arya%20yadav%20project/web/src/app/(protected)/projects/[projectId]/rooms/[roomId]/designs/[designId]/page.tsx)) via [design-detail-client.tsx](file:///home/rudra/Music/arya%20yadav%20project/web/src/components/designer/comparison/design-detail-client.tsx):
- Lifted `usePrivateComparisonImages` into `DesignDetailClient` (`DesignComparisonWorkspaceInner`) so `<DesignComparisonWorkspace />` and `<ShopYourDesignSection />` share the exact same short-lived private signed `generatedUrl` with **zero duplicate network requests**.
- Desktop layout: Left `InteractiveDesignImage` (`lg:col-span-7`) + Right `FurnitureRecommendationPanel` (`lg:col-span-5`); Bottom `FurnitureObjectList` + `DesignFurnishingSummary`.
- Mobile layout: `InteractiveDesignImage`, button opening accessible `MobileRecommendationDrawer`, expandable `FurnitureObjectList`, and stacked `DesignFurnishingSummary`.

## 2. Hotspot Coordinate Transformation & Image Alignment
Implemented in [recommendations.py](file:///home/rudra/Music/arya%20yadav%20project/api/app/ai/furniture_recognition/recommendations.py) and [hotspots.ts](file:///home/rudra/Music/arya%20yadav%20project/web/src/lib/designer/hotspots.ts):
- Backend `compute_hotspot_anchor()` derives normalized center anchors `(x + width/2, y + height/2)` strictly from validated `NormalizedBoundingBox` (`[0, 1]`). Missing or invalid boxes return `None` — **coordinates are never fabricated**.
- Frontend `computeContainedImageRect()` computes the exact rendered content rectangle inside an `object-contain` container accounting for aspect ratio and top/bottom or left/right letterboxing via `ResizeObserver` + `naturalWidth`/`naturalHeight`.
- `projectHotspotToContainerPixels()` clamps markers inside the rendered image content rectangle (`markerPaddingPx=22`) so markers never appear outside the image.
- `resolveOverlappingHotspots()` deterministically separates clustered markers (`minDistancePx=38`) while staying clamped within the rendered rect.
- Zoom (`1×` / `1.5×` / `2×`) and expanded/Fullscreen dialog re-project anchors directly inside the active stage rectangle.
- Hotspots attach **only** to the AI-generated room image — never to the original room photograph — and explicitly state localization is approximate (not pixel-perfect).

## 3. Object Selection State & URL Synchronization
- Selected object ID synchronizes bidirectionally between hotspots, `FurnitureObjectList`, and the `?object=<id>` URL query parameter (`window.history.replaceState`), validated by `SAFE_OBJECT_ID_RE` (`^[a-zA-Z0-9_-]{1,64}$`).
- `AbortController` + monotonic request tokens prevent stale responses from overwriting newer selections, views, or subtotal estimates.
- Temporary selections remain in page memory (no `localStorage`/`sessionStorage`).

## 4. Recommendation Views & Eligibility Rules
Reuses `PART 13.12` `FurnitureMatchRankingService` / `FurnitureMatchingService` and `PART 13.9` `_Snapshot` eligibility (published products, active ancestors/variants/brands/retailers, approved-rights ready media, verified-domain offers):
- `best_match`: Deduplicated canonical products ranked by compatibility score + evidence coverage.
- `budget_friendly`: Same-variant, same-currency eligible priced offers sorted ascending by price (respecting `max_budget`).
- `similar_style`: Products matching detected/preferred style tags.
- `similar_color`: Products matching detected dominant colors on the exact candidate variant.
- `available_products`: Freshly verified `in_stock` or `preorder` offers only.
- Views with zero supporting items are cleanly disabled with explanatory reasons. Unmapped objects return a genuine no-match state without substituting unrelated furniture.

## 5. Furnishing Summary Calculation (`DesignFurnishingSummaryService`)
- Strictly read-only and **never trusts client-submitted prices, discounts, scores, or labels** (`extra="forbid"` rejects tampered fields like `unit_price` with `422`).
- Verifies object belongs to the design, product is eligible, variant belongs to product, and offer belongs to variant + matches requested currency (no FX mixing).
- Rejects duplicate `object_id` entries (`400 DUPLICATE_OBJECT_SELECTION`).
- Counts separate recognized furniture instances independently (e.g., two `"Dining Chair"` instances sum separately).
- Uses `Decimal` arithmetic (`ROUND_HALF_UP`, `0.01`).
- Only **fresh** same-currency eligible offers sum into `estimated_subtotal`. Stale, unknown, currency-mismatched, or ineligible selections are excluded and set `is_subtotal_incomplete=True`.
- Explicitly excludes shipping, taxes, installation, labor, and unrecognized items; selections do **not** edit the AI-generated room image.

## 6. Authenticated API Endpoints
Extended [furniture_recognition.py](file:///home/rudra/Music/arya%20yadav%20project/api/app/api/v1/endpoints/furniture_recognition.py) (all require `get_current_user`, return `Cache-Control: private, no-store` / `Pragma: no-cache`, and return `503` when `ai_furniture_matching_enabled=False`):
- `GET /api/v1/designs/{design_id}/furniture-recommendations`
- `GET /api/v1/designs/{design_id}/furniture-objects/{object_id}/recommendations`
- `POST /api/v1/designs/{design_id}/furniture-summary/estimate`
- Reuses `POST /api/v1/designs/{design_id}/furniture-matches/refresh` from `PART 13.12`.

Next.js CSRF-guarded proxy routes live under `web/src/app/api/designer/designs/[designId]/`.

## 7. Privacy, AI Cost Controls & Accessibility
- Opening the page never initiates paid AI recognition automatically.
- Hotspot clicks, view switches, budget filtering, match refresh, and subtotal estimation perform **zero** paid AI vision calls.
- Private signed image URLs are never persisted in browser storage or routed through `/_next/image`.
- Accessibility (targeting WCAG 2.2 AA): `44×44px` minimum hotspot hit targets, numbered non-color indicators (`aria-pressed`), keyboard arrow navigation across hotspots, visible `2px` `--ring` focus states, `aria-live="polite"` selection announcements, `Escape` close & focus trap in expanded dialog, `motion-reduce:transition-none`, and full keyboard object-list alternative for items without bounding boxes.

## 8. Verification & Known Limitations
- **Offline tests only:** No live PostgreSQL server, Supabase Storage, Redis worker, approved vision AI SDK, or real generated-room dataset exists in this workspace.
- Live RLS cross-user tests, direct Supabase Data API bypass tests, Storage media-rights revocation integration tests, and authenticated browser E2E checks against real designs remain pending infrastructure provisioning.
