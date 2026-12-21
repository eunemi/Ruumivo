-- Ruumivo AI Furniture Recognition & Catalogue Matching Migration (PART 13.12)
-- Forward-only, non-destructive migration designed for PostgreSQL 15+ / Supabase.
--
-- Extensions Policy:
--   - Does NOT enable `pgvector` or any unapproved extension.
--
-- Privacy & Relationship Integrity Policy:
--   - Recognition runs, detected objects, and matches are PRIVATE to `user_id` (`auth.uid()`).
--   - Zero exposure to anonymous/public catalogue endpoints.
--   - Composite FKs enforce that `variant_id` belongs to `product_id` and
--     `retailer_offer_id` belongs to `variant_id`.

-- Ensure composite uniqueness target on offers `(id, variant_id)` exists for strict FK integrity.
ALTER TABLE public.furniture_retailer_offers
  DROP CONSTRAINT IF EXISTS uq_furniture_offer_id_variant,
  ADD CONSTRAINT uq_furniture_offer_id_variant UNIQUE (id, variant_id);

-- ---------------------------------------------------------------------------
-- 1. `public.furniture_recognition_runs`
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.furniture_recognition_runs (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  generated_design_id UUID NOT NULL REFERENCES public.generated_designs(id) ON DELETE CASCADE,
  source_image_identity TEXT NOT NULL,
  background_job_id UUID NULL REFERENCES public.background_jobs(id) ON DELETE SET NULL,
  ai_usage_record_id UUID NULL REFERENCES public.ai_usage_records(id) ON DELETE SET NULL,
  provider TEXT NOT NULL,
  model TEXT NOT NULL,
  schema_version TEXT NOT NULL DEFAULT 'furn-rec-v1.0.0',
  recognition_policy_version TEXT NOT NULL DEFAULT 'rec-policy-v1.0.0',
  idempotency_key TEXT NULL,
  status TEXT NOT NULL DEFAULT 'queued',
  object_count INTEGER NOT NULL DEFAULT 0,
  analysis_limitations TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
  error_summary TEXT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),
  completed_at TIMESTAMPTZ NULL,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),

  CONSTRAINT fr_run_status_valid CHECK (
    status IN ('queued', 'processing', 'completed', 'partial', 'failed', 'cancelled')
  ),
  CONSTRAINT fr_run_obj_count_nonneg CHECK (object_count >= 0),
  CONSTRAINT fr_run_idempotency_len CHECK (
    idempotency_key IS NULL OR pg_catalog.char_length(idempotency_key) BETWEEN 8 AND 128
  )
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_fr_runs_user_idempotency
  ON public.furniture_recognition_runs (user_id, idempotency_key)
  WHERE idempotency_key IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_fr_runs_design_policy
  ON public.furniture_recognition_runs (generated_design_id, source_image_identity, recognition_policy_version, status);

DROP TRIGGER IF EXISTS trg_fr_runs_set_updated_at ON public.furniture_recognition_runs;
CREATE TRIGGER trg_fr_runs_set_updated_at
  BEFORE UPDATE ON public.furniture_recognition_runs
  FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

-- ---------------------------------------------------------------------------
-- 2. `public.recognized_furniture_objects`
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.recognized_furniture_objects (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  recognition_run_id UUID NOT NULL REFERENCES public.furniture_recognition_runs(id) ON DELETE CASCADE,
  category_id UUID NULL REFERENCES public.furniture_categories(id) ON DELETE SET NULL,
  object_label TEXT NOT NULL,
  object_description TEXT NULL,
  normalized_bounding_box JSONB NULL,
  recognized_attributes JSONB NOT NULL DEFAULT '{}'::jsonb,
  visibility_status TEXT NOT NULL DEFAULT 'visible',
  occlusion_status TEXT NOT NULL DEFAULT 'unknown',
  uncertainty_notes TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
  created_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),

  CONSTRAINT rfo_label_len CHECK (pg_catalog.char_length(object_label) BETWEEN 1 AND 120),
  CONSTRAINT rfo_visibility_valid CHECK (visibility_status IN ('visible', 'partial', 'uncertain')),
  CONSTRAINT rfo_occlusion_valid CHECK (occlusion_status IN ('none', 'partial', 'heavy', 'unknown')),
  CONSTRAINT rfo_bbox_shape CHECK (
    normalized_bounding_box IS NULL
    OR (
      pg_catalog.jsonb_typeof(normalized_bounding_box) = 'object'
      AND (normalized_bounding_box ? 'x')
      AND (normalized_bounding_box ? 'y')
      AND (normalized_bounding_box ? 'width')
      AND (normalized_bounding_box ? 'height')
    )
  )
);

CREATE INDEX IF NOT EXISTS idx_rfo_run_id
  ON public.recognized_furniture_objects (recognition_run_id);

-- ---------------------------------------------------------------------------
-- 3. `public.furniture_catalogue_matches` (strict composite FK integrity)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.furniture_catalogue_matches (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  recognized_object_id UUID NOT NULL REFERENCES public.recognized_furniture_objects(id) ON DELETE CASCADE,
  product_id UUID NOT NULL REFERENCES public.furniture_products(id) ON DELETE CASCADE,
  variant_id UUID NOT NULL,
  retailer_offer_id UUID NULL,
  ranking_policy_version TEXT NOT NULL DEFAULT 'rank-v1.0.0',
  compatibility_score NUMERIC(5,4) NOT NULL,
  evidence_coverage NUMERIC(5,4) NOT NULL,
  match_classification TEXT NOT NULL,
  match_explanation JSONB NOT NULL DEFAULT '[]'::jsonb,
  rank INTEGER NOT NULL,
  matched_at TIMESTAMPTZ NOT NULL DEFAULT pg_catalog.now(),

  CONSTRAINT fcm_variant_belongs_to_product
    FOREIGN KEY (variant_id, product_id)
    REFERENCES public.furniture_product_variants (id, product_id)
    ON DELETE CASCADE,
  CONSTRAINT fcm_offer_belongs_to_variant
    FOREIGN KEY (retailer_offer_id, variant_id)
    REFERENCES public.furniture_retailer_offers (id, variant_id)
    ON DELETE SET NULL (retailer_offer_id),
  CONSTRAINT fcm_score_bounds CHECK (compatibility_score BETWEEN 0 AND 1),
  CONSTRAINT fcm_coverage_bounds CHECK (evidence_coverage BETWEEN 0 AND 1),
  CONSTRAINT fcm_class_valid CHECK (
    match_classification IN (
      'strong_candidate',
      'similar_candidate',
      'alternative_candidate',
      'insufficient_evidence'
    )
  ),
  CONSTRAINT fcm_rank_positive CHECK (rank BETWEEN 1 AND 20),
  CONSTRAINT uq_fcm_object_rank UNIQUE (recognized_object_id, ranking_policy_version, rank)
);

CREATE INDEX IF NOT EXISTS idx_fcm_object_id
  ON public.furniture_catalogue_matches (recognized_object_id, rank);

-- ---------------------------------------------------------------------------
-- 4. Owner-Scoped Private RLS (zero public catalogue exposure)
-- ---------------------------------------------------------------------------
ALTER TABLE public.furniture_recognition_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.recognized_furniture_objects ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.furniture_catalogue_matches ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON TABLE
  public.furniture_recognition_runs,
  public.recognized_furniture_objects,
  public.furniture_catalogue_matches
FROM PUBLIC, anon, authenticated;

GRANT SELECT ON TABLE
  public.furniture_recognition_runs,
  public.recognized_furniture_objects,
  public.furniture_catalogue_matches
TO authenticated;

GRANT ALL ON TABLE
  public.furniture_recognition_runs,
  public.recognized_furniture_objects,
  public.furniture_catalogue_matches
TO service_role;

DROP POLICY IF EXISTS fr_runs_select_own ON public.furniture_recognition_runs;
CREATE POLICY fr_runs_select_own
  ON public.furniture_recognition_runs FOR SELECT TO authenticated
  USING (user_id = auth.uid());

DROP POLICY IF EXISTS rfo_select_own ON public.recognized_furniture_objects;
CREATE POLICY rfo_select_own
  ON public.recognized_furniture_objects FOR SELECT TO authenticated
  USING (
    EXISTS (
      SELECT 1 FROM public.furniture_recognition_runs AS r
      WHERE r.id = recognized_furniture_objects.recognition_run_id
        AND r.user_id = auth.uid()
    )
  );

DROP POLICY IF EXISTS fcm_select_own ON public.furniture_catalogue_matches;
CREATE POLICY fcm_select_own
  ON public.furniture_catalogue_matches FOR SELECT TO authenticated
  USING (
    EXISTS (
      SELECT 1
      FROM public.recognized_furniture_objects AS o
      INNER JOIN public.furniture_recognition_runs AS r ON r.id = o.recognition_run_id
      WHERE o.id = furniture_catalogue_matches.recognized_object_id
        AND r.user_id = auth.uid()
    )
  );
