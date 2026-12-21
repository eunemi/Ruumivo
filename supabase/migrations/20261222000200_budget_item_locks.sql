-- Ruumivo Budget-Based Furniture Alternatives & Optimization (PART 14.8)
-- Additive forward-only migration adding `is_locked` protection to `public.room_budget_items`
-- and a partial lookup index for unlocked planned optimization candidates.

ALTER TABLE public.room_budget_items
  ADD COLUMN IF NOT EXISTS is_locked BOOLEAN NOT NULL DEFAULT false;

CREATE INDEX IF NOT EXISTS idx_rbi_plan_unlocked_planned
  ON public.room_budget_items (budget_plan_id, category_id)
  WHERE expense_status = 'planned' AND is_locked = false;

COMMENT ON COLUMN public.room_budget_items.is_locked IS
  'When true, room budget optimization skips this item and preserves the user selection.';
