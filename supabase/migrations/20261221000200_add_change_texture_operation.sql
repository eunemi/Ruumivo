-- Ruumivo PART 14.5 — Minimal forward-only migration adding 'change_texture'
-- to public.design_edit_requests.der_operation_type_valid.
-- Reuses existing public.furniture_attribute_definitions for material/color/texture/finish
-- metadata (zero duplicate material database introduced).

ALTER TABLE public.design_edit_requests
  DROP CONSTRAINT IF EXISTS der_operation_type_valid,
  ADD CONSTRAINT der_operation_type_valid CHECK (
    operation_type IN (
      'replace_furniture',
      'add_furniture',
      'remove_furniture',
      'change_color',
      'change_material',
      'change_texture',
      'change_finish',
      'adjust_furniture_placement',
      'adjust_decor'
    )
  );
