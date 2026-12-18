-- Ruumivo Proposed Furniture Taxonomy & Attribute Seed (PART 13.1)
-- INTENDED ONLY FOR EXPLICITLY AUTHORIZED LOCAL/DEVELOPMENT ENVIRONMENTS.
-- Kept separate from `supabase/seed.sql` so it is never applied implicitly.
--
-- Integrity & Honesty Notes:
--   - Contains ONLY top-level category taxonomy, controlled attribute definitions,
--     and category-to-attribute mappings.
--   - Contains ZERO brands, ZERO retailers, ZERO affiliate IDs, ZERO products,
--     ZERO prices, ZERO images, and ZERO fictional landing page items.
--   - Idempotent (`ON CONFLICT DO NOTHING`); safe to re-run without overwriting operator edits.

BEGIN;

-- ---------------------------------------------------------------------------
-- 1. Proposed Top-Level Furniture Categories (11 categories)
-- ---------------------------------------------------------------------------
INSERT INTO public.furniture_categories (
  parent_id,
  name,
  slug,
  description,
  image_path,
  sort_order,
  is_active
)
VALUES
  (NULL, 'Sofas and Seating', 'sofas-and-seating', 'Sofas, sectionals, loveseats, ottomans, and upholstered lounge seating.', NULL, 10, true),
  (NULL, 'Beds and Bedroom Furniture', 'beds-and-bedroom-furniture', 'Beds, nightstands, dressers, wardrobes, and bedroom storage pieces.', NULL, 20, true),
  (NULL, 'Tables', 'tables', 'Coffee tables, side tables, console tables, and accent surface tables.', NULL, 30, true),
  (NULL, 'Chairs', 'chairs', 'Accent chairs, lounge chairs, dining chairs, armchairs, and stools.', NULL, 40, true),
  (NULL, 'Storage and Cabinets', 'storage-and-cabinets', 'Bookshelves, sideboards, TV units, chests, and modular storage cabinets.', NULL, 50, true),
  (NULL, 'Lighting', 'lighting', 'Floor lamps, table lamps, pendant lights, chandeliers, and wall sconces.', NULL, 60, true),
  (NULL, 'Rugs and Textiles', 'rugs-and-textiles', 'Area rugs, dhurries, curtains, throws, cushions, and soft furnishings.', NULL, 70, true),
  (NULL, 'Home Decor', 'home-decor', 'Mirrors, planters, vases, wall art, ceramics, and decorative accents.', NULL, 80, true),
  (NULL, 'Office Furniture', 'office-furniture', 'Work desks, ergonomic chairs, filing units, and home-office shelving.', NULL, 90, true),
  (NULL, 'Outdoor and Balcony Furniture', 'outdoor-and-balcony-furniture', 'Weather-suitable seating, bistro sets, balcony tables, and patio accents.', NULL, 100, true),
  (NULL, 'Kitchen and Dining Furniture', 'kitchen-and-dining-furniture', 'Dining tables, benches, bar stools, crockery units, and kitchen islands.', NULL, 110, true)
ON CONFLICT (slug) DO NOTHING;

-- ---------------------------------------------------------------------------
-- 2. Controlled Furniture Attribute Definitions (12 reusable definitions)
-- ---------------------------------------------------------------------------
INSERT INTO public.furniture_attribute_definitions (
  code,
  name,
  description,
  data_type,
  unit,
  scope,
  allowed_options,
  validation_rules,
  is_filterable,
  is_active,
  sort_order
)
VALUES
  ('primary_material', 'Primary Material', 'Dominant structural or surface material (e.g., teak wood, engineered wood, steel).', 'text', NULL, 'both', NULL, '{"max_length": 120}'::jsonb, true, true, 10),
  ('secondary_material', 'Secondary Material', 'Supporting accent, trim, or frame material.', 'text', NULL, 'both', NULL, '{"max_length": 120}'::jsonb, true, true, 20),
  ('upholstery_material', 'Upholstery Material', 'Outer seating or headboard covering material (e.g., cotton linen, bouclé, leather).', 'text', NULL, 'variant', NULL, '{"max_length": 120}'::jsonb, true, true, 30),
  ('finish', 'Finish', 'Surface treatment or coating (e.g., matte natural oil, brushed brass, walnut veneer).', 'text', NULL, 'variant', NULL, '{"max_length": 120}'::jsonb, true, true, 40),
  ('seating_capacity', 'Seating Capacity', 'Intended number of seated adults.', 'integer', 'seats', 'both', NULL, '{"min": 1, "max": 20}'::jsonb, true, true, 50),
  ('assembly_required', 'Assembly Required', 'Indicates whether end-user or technician assembly is required after delivery.', 'boolean', NULL, 'product', NULL, '{}'::jsonb, true, true, 60),
  ('suitability', 'Indoor / Outdoor Suitability', 'Declared placement suitability based on verified material specification.', 'enum', NULL, 'product', ARRAY['indoor', 'outdoor', 'indoor_outdoor'], '{}'::jsonb, true, true, 70),
  ('storage_capacity', 'Storage Capacity', 'Qualitative or manufacturer-stated capacity description without fabricating volume.', 'text', NULL, 'both', NULL, '{"max_length": 160}'::jsonb, false, true, 80),
  ('care_instructions', 'Care Instructions', 'Cleaning and maintenance guidance from the manufacturer or verified source.', 'text', NULL, 'product', NULL, '{"max_length": 1000}'::jsonb, false, true, 90),
  ('lighting_type', 'Lighting Type', 'Primary illumination function or fixture format.', 'enum', NULL, 'product', ARRAY['ambient', 'task', 'accent', 'pendant', 'floor', 'table', 'wall', 'ceiling'], '{}'::jsonb, true, true, 100),
  ('furniture_configuration', 'Furniture Configuration', 'Structural layout form (e.g., L-shaped left-facing, 3-seater, modular 4-drawer).', 'text', NULL, 'variant', NULL, '{"max_length": 160}'::jsonb, true, true, 110),
  ('color_family', 'Color Family', 'Normalized broad color grouping for search and filter facets.', 'multi_enum', NULL, 'variant', ARRAY['neutral', 'white', 'beige', 'brown', 'black', 'grey', 'green', 'blue', 'terracotta', 'yellow', 'pink', 'metallic', 'multicolor'], '{}'::jsonb, true, true, 120)
ON CONFLICT (code) DO NOTHING;

-- ---------------------------------------------------------------------------
-- 3. Proposed Category-to-Attribute Applicability Mappings
-- ---------------------------------------------------------------------------
INSERT INTO public.furniture_category_attributes (category_id, attribute_id, is_required, sort_order)
SELECT c.id, d.id, mapping.is_required, mapping.sort_order
FROM (
  VALUES
    -- Sofas and Seating
    ('sofas-and-seating', 'primary_material', false, 10),
    ('sofas-and-seating', 'upholstery_material', false, 20),
    ('sofas-and-seating', 'seating_capacity', false, 30),
    ('sofas-and-seating', 'furniture_configuration', false, 40),
    ('sofas-and-seating', 'color_family', false, 50),
    ('sofas-and-seating', 'assembly_required', false, 60),
    ('sofas-and-seating', 'suitability', false, 70),
    -- Beds and Bedroom Furniture
    ('beds-and-bedroom-furniture', 'primary_material', false, 10),
    ('beds-and-bedroom-furniture', 'finish', false, 20),
    ('beds-and-bedroom-furniture', 'storage_capacity', false, 30),
    ('beds-and-bedroom-furniture', 'assembly_required', false, 40),
    -- Tables
    ('tables', 'primary_material', false, 10),
    ('tables', 'secondary_material', false, 20),
    ('tables', 'finish', false, 30),
    ('tables', 'assembly_required', false, 40),
    -- Chairs
    ('chairs', 'primary_material', false, 10),
    ('chairs', 'upholstery_material', false, 20),
    ('chairs', 'seating_capacity', false, 30),
    ('chairs', 'assembly_required', false, 40),
    -- Storage and Cabinets
    ('storage-and-cabinets', 'primary_material', false, 10),
    ('storage-and-cabinets', 'finish', false, 20),
    ('storage-and-cabinets', 'storage_capacity', false, 30),
    ('storage-and-cabinets', 'furniture_configuration', false, 40),
    ('storage-and-cabinets', 'assembly_required', false, 50),
    -- Lighting
    ('lighting', 'primary_material', false, 10),
    ('lighting', 'finish', false, 20),
    ('lighting', 'lighting_type', false, 30),
    ('lighting', 'suitability', false, 40),
    -- Rugs and Textiles
    ('rugs-and-textiles', 'primary_material', false, 10),
    ('rugs-and-textiles', 'color_family', false, 20),
    ('rugs-and-textiles', 'care_instructions', false, 30),
    -- Home Decor
    ('home-decor', 'primary_material', false, 10),
    ('home-decor', 'finish', false, 20),
    ('home-decor', 'suitability', false, 30),
    -- Office Furniture
    ('office-furniture', 'primary_material', false, 10),
    ('office-furniture', 'finish', false, 20),
    ('office-furniture', 'furniture_configuration', false, 30),
    ('office-furniture', 'assembly_required', false, 40),
    -- Outdoor and Balcony Furniture
    ('outdoor-and-balcony-furniture', 'primary_material', false, 10),
    ('outdoor-and-balcony-furniture', 'suitability', true, 20),
    ('outdoor-and-balcony-furniture', 'seating_capacity', false, 30),
    ('outdoor-and-balcony-furniture', 'care_instructions', false, 40),
    -- Kitchen and Dining Furniture
    ('kitchen-and-dining-furniture', 'primary_material', false, 10),
    ('kitchen-and-dining-furniture', 'finish', false, 20),
    ('kitchen-and-dining-furniture', 'seating_capacity', false, 30),
    ('kitchen-and-dining-furniture', 'assembly_required', false, 40)
) AS mapping(category_slug, attr_code, is_required, sort_order)
INNER JOIN public.furniture_categories AS c ON c.slug = mapping.category_slug
INNER JOIN public.furniture_attribute_definitions AS d ON d.code = mapping.attr_code
ON CONFLICT (category_id, attribute_id) DO NOTHING;

COMMIT;
