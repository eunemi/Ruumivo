# Furniture Replacement Quality Evaluation (`PART 14.3`)

## 1. Evaluation Separation Contract
`ReplacementQualityEvaluation` explicitly decouples:
- `technical_validation_status`: `passed | failed | not_evaluated` (deterministic byte size, Pillow decode, JPEG/PNG/WEBP format, aspect-ratio tolerance `<= 8%`).
- `geometry_validation_status`: `accepted | review_required | rejected | not_evaluated` (reuses geometry preservation policy).
- `replacement_quality_status`: `accepted | review_required | rejected | not_evaluated` (defaults to `not_evaluated` unless a separately approved paid vision evaluator is authorized and budgeted).

No similarity percentages, calibrated confidence scores, exact product reproduction guarantees, or physical room fit claims are emitted.

## 2. Publication Gating Rule
A replacement revision becomes `available` (and eligible to advance `current_revision_id` if the user has not moved away) **only** when:
- `technical_validation_status == "passed"`
- `geometry_validation_status == "accepted"`
- `replacement_quality_status == "accepted"`

Failed outputs persist as `rejected`; incomplete/unverified outputs persist as `review_required`. Rejected or unvalidated results are never auto-published or auto-regenerated.

## 3. Actual Visual Evaluation Status
- **Not performed on live AI imagery:** Zero paid external image-editing or vision-evaluation requests were executed in this workspace. Mocked `deterministic_test` tests verify state transitions and invariants only — **they do not establish visual replacement quality**.
- Before enabling live replacement, approve a provider/model, image count, request count, spending cap, and evaluation rubric covering replacement fidelity, unrelated-furniture stability, architectural preservation, perspective, lighting/shadows, and artifact rejection.
