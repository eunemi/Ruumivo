# Ruumivo — AI Engine Cost Estimation & Spend Protection Strategy

> **Status:** **Proposed Financial Model (Pending PoC Metering & Approval)**
> **Reference Pricing Date:** **December 17, 2026**
> **Reference FX Assumption:** **`1 USD = ₹92.50 INR`** (mid-band of RBI / FBIL Dec 1–15, 2026 reference band `₹92.0456 – ₹93.0431`).
> **Product Boundary:** Ruumivo has not introduced paid user subscriptions or billing gateways in `Phase 3`. All operational cost projections estimate platform unit economics and cost-protection controls prior to enabling user-triggered AI runs. Also note that `rooms.budget_min` / `rooms.budget_max` guide interior design material tiers only — live furniture pricing and e-commerce matching remain deferred to `Phase 4`.

---

## 1. Per-Room AI Unit Cost Model (Proposed Primary Stack)

Evaluated against **Option A — Unified Google Cloud Vertex AI** (`gemini-2.5-flash` Vision + `gemini-3.1-flash-image` Image Editing) as specified in [docs/AI_PROVIDER_EVALUATION.md](./AI_PROVIDER_EVALUATION.md):

| Pipeline Stage | Model / Component | Pricing Basis Verified (`2026-12-17`) | Per-Room Unit Estimate (`USD`) | Notes & Uncertainty |
| :--- | :--- | :--- | :---: | :--- |
| **1. Input Ingestion** | FastAPI + Pillow (`room-originals`) | Server CPU already running; `0` AI vendor tokens | `$0.0000` | Strips EXIF/GPS & caps longest side `<= 2048 px` |
| **2. Vision Analysis (`RoomAnalysisV1`)** | `gemini-2.5-flash` (Vertex AI) | `$0.30 / 1M` in, `$2.50 / 1M` out (`~1,548` image tokens across `6 x 768px` tiles + `~600` prompt tokens + `~700` JSON out tokens) | **`$0.0024`** | Deterministic prompt cache hit on repeated style runs reduces amortized cost further |
| **3. Design & Prompt Builder** | Deterministic Python + `public.interior_styles` | Server logic only | `$0.0000` | Translates style, palette, and budget band without extra LLM call |
| **4A. Image Edit — Base Tier** | `gemini-3.1-flash-image` (`~1K` / standard Studio tier) | Published Studio/low-tier reference rate | **`$0.0450 / image`** | Must confirm exact Vertex AI Mumbai tariff at launch resolution |
| **4B. Image Edit — Conservative Tier** | `gemini-3.1-flash-image` (Vertex AI higher/standard resolution tier) | Published Vertex AI `gemini-3.1-flash-image` reference tier | **`$0.0672 / image`** | Used for conservative production budgeting until PoC meters `usageMetadata` |
| **5. Post-Validation & Storage** | Pillow geometry/aspect check | Server CPU only | `$0.0000` | Optional future Vision QA referee (`+$0.0024/img`) excluded from MVP baseline |
| **6. Retry & Transient Loss Buffer** | `+8.0%` factor across Vision + Generation | Accounts for rate-limit retries, malformed JSON reprompts, or failed mid-stream calls that vendor billing may charge | **`× 1.08`** | Conservative buffer; production telemetry tracks true wasted-call percentage |

### Net Effective Cost Per Room Redesign (Including `+8%` Retry Buffer)

| Variation Mode | Cost Tier | Effective Cost (`USD / room`) | Effective Cost (`INR / room @ ₹92.50`) |
| :--- | :--- | :---: | :---: |
| **1 Redesign Image / Room** | Base (`$0.0450/img`) | **`$0.0512`** (`$0.051192`) | **`₹4.74`** |
| **1 Redesign Image / Room** | Conservative (`$0.0672/img`) | **`$0.0752`** (`$0.075168`) | **`₹6.95`** |
| **3 Redesign Images / Room** | Base (`$0.0450/img`) | **`$0.1484`** (`$0.148392`) | **`₹13.73`** |
| **3 Redesign Images / Room** | Conservative (`$0.0672/img`) | **`$0.2203`** (`$0.220320`) | **`₹20.38`** |

---

## 2. Storage, Egress & Infrastructure Assumptions

- **Media Footprint Assumptions:**
  - Normalized uploaded room photograph (`room-originals`): **`0.75 MB`** average JPEG (`<= 2048 px`, quality `90`).
  - Normalized generated redesign output (`redesign-outputs`): **`0.75 MB`** average JPEG/WebP per variation.
  - Signed preview views per generated variation: **`5` views** per month (`5 × 0.75 MB = 3.75 MB` egress per variation).
- **Supabase Pro Baseline (`$25/mo`):** Includes **`100 GB`** storage and **`250 GB`** uncached egress; overages billed at **`$0.0213 / GB / mo` storage** and **`$0.09 / GB` egress** per published Supabase Pro pricing. *(Note: `100 rooms/mo` fits inside Supabase Free limits [`1 GB` / `5 GB`], though production deployments require Supabase Pro `$25/mo` to prevent Free-tier project pausing.)*
- **Fixed Infrastructure Assumption (Explicitly Labeled Non-AI Estimate):**
  - **`$45.00 / mo`** assumed baseline for `100 – 10,000` rooms/mo = `$25.00` Supabase Pro + `$20.00` starter FastAPI/RQ worker + managed loopback/small Redis instance.
  - **`$200.00 / mo`** assumed scaled compute/Redis baseline at `100,000` rooms/mo (~3,300 rooms/day requiring multi-worker concurrency). *Actual cloud VM/PaaS invoices vary by chosen host (Render/Fly/Cloud Run/AWS).*

---

## 3. Monthly Cost Scenarios (`100` to `100,000` Rooms / Month)

> Tables separate **Variable AI Spend**, **Supabase Storage/Egress Overages**, and **Assumed Fixed Baseline Infra** cleanly so product owners can inspect pure AI unit scaling independently of hosting choices.

### Scenario A — 1 Variation Per Room (Recommended Default Launch Experience)

| Monthly Volume | Cost Tier | Monthly AI Spend (`USD`) | Monthly AI Spend (`INR`) | Cumulative Data (Storage / Egress) | Supabase Overages (`USD`) | Assumed Fixed Infra (`USD`) | **Est. Monthly Total (`USD`)** | **Est. Monthly Total (`INR`)** |
| ---: | :--- | ---: | ---: | :---: | ---: | ---: | ---: | ---: |
| **100 rooms** | Base (`$0.045`) | `$5.12` | `₹474` | `0.15 GB` / `0.37 GB` | `$0.00` | `$45.00` | **`$50.12`** | **`₹4,636`** |
| **100 rooms** | Conservative (`$0.0672`) | `$7.52` | `₹695` | `0.15 GB` / `0.37 GB` | `$0.00` | `$45.00` | **`$52.52`** | **`₹4,858`** |
| **1,000 rooms** | Base (`$0.045`) | `$51.19` | `₹4,735` | `1.46 GB` / `3.66 GB` | `$0.00` | `$45.00` | **`$96.19`** | **`₹8,898`** |
| **1,000 rooms** | Conservative (`$0.0672`) | `$75.17` | `₹6,953` | `1.46 GB` / `3.66 GB` | `$0.00` | `$45.00` | **`$120.17`** | **`₹11,116`** |
| **10,000 rooms** | Base (`$0.045`) | `$511.92` | `₹47,353` | `14.65 GB` / `36.62 GB` | `$0.00` | `$45.00` | **`$556.92`** | **`₹51,515`** |
| **10,000 rooms** | Conservative (`$0.0672`) | `$751.68` | `₹69,530` | `14.65 GB` / `36.62 GB` | `$0.00` | `$45.00` | **`$796.68`** | **`₹73,693`** |
| **100,000 rooms** | Base (`$0.045`) | `$5,119.20` | `₹473,526` | `146.48 GB` / `366.21 GB` | `$11.45` | `$200.00` | **`$5,330.65`** | **`₹493,085`** |
| **100,000 rooms** | Conservative (`$0.0672`) | `$7,516.80` | `₹695,304` | `146.48 GB` / `366.21 GB` | `$11.45` | `$200.00` | **`$7,728.25`** | **`₹714,863`** |

*(Exact storage overage at `100k` rooms, 1 variation: `46.48 GB × $0.0213 = $0.99` storage + `116.21 GB × $0.09 = $10.46` egress = `$11.45`.)*

### Scenario B — 3 Variations Per Room (High-Engagement Multi-Concept Mode)

| Monthly Volume | Cost Tier | Monthly AI Spend (`USD`) | Monthly AI Spend (`INR`) | Cumulative Data (Storage / Egress) | Supabase Overages (`USD`) | Assumed Fixed Infra (`USD`) | **Est. Monthly Total (`USD`)** | **Est. Monthly Total (`INR`)** |
| ---: | :--- | ---: | ---: | :---: | ---: | ---: | ---: | ---: |
| **100 rooms** | Base (`$0.045`) | `$14.84` | `₹1,373` | `0.29 GB` / `1.10 GB` | `$0.00` | `$45.00` | **`$59.84`** | **`₹5,535`** |
| **100 rooms** | Conservative (`$0.0672`) | `$22.03` | `₹2,038` | `0.29 GB` / `1.10 GB` | `$0.00` | `$45.00` | **`$67.03`** | **`₹6,200`** |
| **1,000 rooms** | Base (`$0.045`) | `$148.39` | `₹13,726` | `2.93 GB` / `10.99 GB` | `$0.00` | `$45.00` | **`$193.39`** | **`₹17,889`** |
| **1,000 rooms** | Conservative (`$0.0672`) | `$220.32` | `₹20,380` | `2.93 GB` / `10.99 GB` | `$0.00` | `$45.00` | **`$265.32`** | **`₹24,542`** |
| **10,000 rooms** | Base (`$0.045`) | `$1,483.92` | `₹137,263` | `29.30 GB` / `109.86 GB` | `$0.00` | `$45.00` | **`$1,528.92`** | **`₹141,425`** |
| **10,000 rooms** | Conservative (`$0.0672`) | `$2,203.20` | `₹203,796` | `29.30 GB` / `109.86 GB` | `$0.00` | `$45.00` | **`$2,248.20`** | **`₹207,959`** |
| **100,000 rooms** | Base (`$0.045`) | `$14,839.20` | `₹1,372,626` | `292.97 GB` / `1,098.63 GB` | `$80.49` | `$200.00` | **`$15,119.69`** | **`₹1,398,571`** |
| **100,000 rooms** | Conservative (`$0.0672`) | `$22,032.00` | `₹2,037,960` | `292.97 GB` / `1,098.63 GB` | `$80.49` | `$200.00` | **`$22,312.49`** | **`₹2,063,905`** |

*(Exact storage overage at `100k` rooms, 3 variations: `192.97 GB × $0.0213 = $4.11` storage + `848.63 GB × $0.09 = $76.38` egress = `$80.49`.)*

---

## 4. Provider Pricing Sensitivity & Verification Gaps

- **`gemini-3.1-flash-image` vs `stability-control-structure` (`$0.05/img`):** Virtually identical variable per-image pricing (`~$0.05–$0.07/img`), confirming structural Phase B escalation does **not** break unit economics if needed later.
- **`flux-kontext-pro` (`~$0.04/run`) & `flux-2-pro` (`~$0.068–$0.09/edit` @ `1.5–2 MP`):** Competitive raw pricing, **but ruled out for non-enterprise standard launch due to standard API ZDR/DPDP risk** (enterprise pricing unquoted/`Unknown`).
- **`gpt-image-2.5-flare` / `sunburst` (OpenAI fallback):** Text/image token pricing (`$5/$8/$30` per 1M) yields estimated medium-tier costs, **but exact output image token billing per resolution tier (`1536x1024`) requires live PoC `usage` verification (`Unverified pending PoC`)**.
- **Scaling Note on Cumulative Storage:** Tables above represent **one monthly cohort**. Keeping 12 months of unpruned `100k rooms/mo` originals + 3 outputs (`~3.5 TB`) grows cold storage charges by `~$74/mo` in month 12 unless archival/deletion policies run.

---

## 5. Cost Protection & Abuse Prevention Strategy (Without Billing/Subscriptions)

Because image generation costs **20x–30x** more per call than text/Vision tokens, launch guardrails must prevent accidental runaway cloud invoices before monetization exists:

1. **Default `1` Variation on Initial Run (`66%` Immediate Spend Reduction):**
   - Generate **`1`** polished primary redesign concept on initial submission (`₹4.74–₹6.95/room`); allow the user to request up to `2` additional variations explicitly only when iterating (`Option: "Generate 2 more looks"`), cutting casual exploration spend by up to `~67%`.
2. **Idempotent Deduplication & Vision Analysis Cache (`Zero Redundant Vision Calls`):**
   - Reuse existing `public.background_jobs` `(user_id, job_type, idempotency_key)` + canonical `request_fingerprint` to block double-clicks and network replay loops.
   - Cache validated `RoomAnalysisV1` keyed by `(room_id, source_image_sha256, vision_schema_version)`. When a user tries 5 different interior styles (`Modern Indian` -> `Japandi` -> `Scandinavian`...) on the same uploaded photo, skip Vision calls on styles 2–5.
3. **Pre-Paid Quality & Content Gate Before Calling Image Editor:**
   - Already enforced upload checks (dimensions, aspect ratio, format) plus Vision `is_usable_interior` verification reject blurry, blank, dark, or non-room screenshots (`~$0.0024` cost) **before** calling `$0.045–$0.0672` image editing.
4. **Per-User Rate Limits & Active Job Quotas:**
   - Enforce existing `JOB_MAX_PENDING_PER_USER=5` and `JOB_QUEUE_MAX_DEPTH=1000` ([docs/BACKGROUND_JOBS.md](./BACKGROUND_JOBS.md)), plus add per-user daily/monthly AI generation caps (`e.g., max 10–20 rooms/day` in beta via PostgreSQL rolling counter + Redis burst limiter).
5. **Cooperative Cancellation Checkpoints & Conservative Retry Policy:**
   - Worker aborts between Vision and Image Generation (or between Variation 1 and Variation 2) whenever `cancel_requested = true`.
   - Disable blind whole-job automatic RQ retries once an external billable Image Generation call has been dispatched (`record provider_request_id` / variation status immediately; retry only confirmed pre-dispatch transient network errors).
6. **Hard Cloud Billing Circuit Breakers & Budget Alerts:**
   - Configure hard monthly project spending budgets and Pub/Sub / webhook alerts in Google Cloud Billing (`Vertex AI` quota caps + RPM limits) and OpenAI organizational monthly caps (`e.g., $25 PoC cap`, staged production caps at `$100` / `$500`) so anomalous loops stop cleanly rather than incurring five-figure bills overnight.
7. **Storage Lifecycle & Orphan Hygiene:**
   - Schedule `storage_orphan_cleanup` workers for abandoned uploads/deleted projects, cap inactive archived room retention per DPDP Section 8(7), and serve WebP/JPEG `<= 2048 px` with `300s` signed URLs rather than lossless PNGs (`4–8 MB` vs `~0.75 MB`).
