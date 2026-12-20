-- Ruumivo Reviewable 2-Level Furniture Taxonomy Proposal (PART 13.4)
-- INTENDED ONLY FOR EXPLICITLY AUTHORIZED LOCAL/DEVELOPMENT REVIEW.
-- Do NOT execute automatically against production without explicit approval.
--
-- Canonical Overlap Classification Rules:
--   1. `Tables` holds living/general tables (`coffee-tables`, `console-tables`, `side-tables`,
--      `nesting-tables`). `dining-tables` lives under `tables` (or cross-linked via room_type
--      `dining_room`), avoiding duplicate dining-table categories in `kitchen-and-dining-furniture`.
--   2. `Chairs` holds general seating (`accent-chairs`, `dining-chairs`, `lounge-chairs`,
--      `rocking-chairs`, `bar-stools`). Specialized ergonomic desk chairs live under
--      `office-furniture` (`office-chairs`); weather-rated balcony seating lives under
--      `outdoor-and-balcony-furniture` (`balcony-chairs`).
--   3. `Office Furniture` covers dedicated workspace furniture (`office-desks`, `office-chairs`,
--      `study-tables`, `office-storage`).
--   4. `Kitchen and Dining Furniture` covers dining sets & kitchen/bar storage (`dining-sets`,
--      `kitchen-islands`, `bar-cabinets`, `crockery-units`, `kitchen-trolleys`).
--
-- Requires `supabase/seeds/furniture_taxonomy_seed.sql` (11 root categories) first.

BEGIN;

INSERT INTO public.furniture_categories (parent_id, name, slug, sort_order, is_active)
SELECT p.id, sub.name, sub.slug, sub.sort_order, true
FROM (
  VALUES
    -- Sofas and Seating
    ('sofas-and-seating', 'Three-seater Sofas', 'three-seater-sofas', 10),
    ('sofas-and-seating', 'Two-seater Sofas', 'two-seater-sofas', 20),
    ('sofas-and-seating', 'Sectional Sofas', 'sectional-sofas', 30),
    ('sofas-and-seating', 'Sofa Beds', 'sofa-beds', 40),
    ('sofas-and-seating', 'Recliners', 'recliners', 50),
    ('sofas-and-seating', 'Loveseats', 'loveseats', 60),
    ('sofas-and-seating', 'Benches and Ottomans', 'benches-and-ottomans', 70),
    -- Beds and Bedroom Furniture
    ('beds-and-bedroom-furniture', 'King Size Beds', 'king-size-beds', 10),
    ('beds-and-bedroom-furniture', 'Queen Size Beds', 'queen-size-beds', 20),
    ('beds-and-bedroom-furniture', 'Single Beds', 'single-beds', 30),
    ('beds-and-bedroom-furniture', 'Storage Beds', 'storage-beds', 40),
    ('beds-and-bedroom-furniture', 'Bunk Beds', 'bunk-beds', 50),
    ('beds-and-bedroom-furniture', 'Bedside Tables', 'bedside-tables', 60),
    ('beds-and-bedroom-furniture', 'Dressing Tables', 'dressing-tables', 70),
    -- Tables
    ('tables', 'Coffee Tables', 'coffee-tables', 10),
    ('tables', 'Dining Tables', 'dining-tables', 20),
    ('tables', 'Console Tables', 'console-tables', 30),
    ('tables', 'Side Tables', 'side-tables', 40),
    ('tables', 'Nesting Tables', 'nesting-tables', 50),
    -- Chairs
    ('chairs', 'Accent Chairs', 'accent-chairs', 10),
    ('chairs', 'Dining Chairs', 'dining-chairs', 20),
    ('chairs', 'Lounge Chairs', 'lounge-chairs', 30),
    ('chairs', 'Rocking Chairs', 'rocking-chairs', 40),
    ('chairs', 'Bar Stools', 'bar-stools', 50),
    -- Storage and Cabinets
    ('storage-and-cabinets', 'Wardrobes', 'wardrobes', 10),
    ('storage-and-cabinets', 'Bookshelves', 'bookshelves', 20),
    ('storage-and-cabinets', 'TV Units', 'tv-units', 30),
    ('storage-and-cabinets', 'Shoe Racks', 'shoe-racks', 40),
    ('storage-and-cabinets', 'Sideboards', 'sideboards', 50),
    ('storage-and-cabinets', 'Display Cabinets', 'display-cabinets', 60),
    ('storage-and-cabinets', 'Chest of Drawers', 'chest-of-drawers', 70),
    -- Lighting
    ('lighting', 'Floor Lamps', 'floor-lamps', 10),
    ('lighting', 'Table Lamps', 'table-lamps', 20),
    ('lighting', 'Pendant Lights', 'pendant-lights', 30),
    ('lighting', 'Chandeliers', 'chandeliers', 40),
    ('lighting', 'Wall Lights', 'wall-lights', 50),
    ('lighting', 'Ceiling Lights', 'ceiling-lights', 60),
    -- Rugs and Textiles
    ('rugs-and-textiles', 'Area Rugs', 'area-rugs', 10),
    ('rugs-and-textiles', 'Runners', 'runners', 20),
    ('rugs-and-textiles', 'Curtains', 'curtains', 30),
    ('rugs-and-textiles', 'Cushions', 'cushions', 40),
    ('rugs-and-textiles', 'Throws', 'throws', 50),
    -- Home Decor
    ('home-decor', 'Vases', 'vases', 10),
    ('home-decor', 'Wall Art', 'wall-art', 20),
    ('home-decor', 'Mirrors', 'mirrors', 30),
    ('home-decor', 'Decorative Objects', 'decorative-objects', 40),
    ('home-decor', 'Indoor Planters', 'indoor-planters', 50),
    ('home-decor', 'Wall Clocks', 'wall-clocks', 60),
    -- Office Furniture
    ('office-furniture', 'Office Desks', 'office-desks', 10),
    ('office-furniture', 'Office Chairs', 'office-chairs', 20),
    ('office-furniture', 'Study Tables', 'study-tables', 30),
    ('office-furniture', 'Office Storage', 'office-storage', 40),
    -- Outdoor and Balcony Furniture
    ('outdoor-and-balcony-furniture', 'Outdoor Seating', 'outdoor-seating', 10),
    ('outdoor-and-balcony-furniture', 'Balcony Chairs', 'balcony-chairs', 20),
    ('outdoor-and-balcony-furniture', 'Outdoor Tables', 'outdoor-tables', 30),
    ('outdoor-and-balcony-furniture', 'Patio Sets', 'patio-sets', 40),
    ('outdoor-and-balcony-furniture', 'Garden Benches', 'garden-benches', 50),
    -- Kitchen and Dining Furniture
    ('kitchen-and-dining-furniture', 'Dining Sets', 'dining-sets', 10),
    ('kitchen-and-dining-furniture', 'Kitchen Islands', 'kitchen-islands', 20),
    ('kitchen-and-dining-furniture', 'Bar Cabinets', 'bar-cabinets', 30),
    ('kitchen-and-dining-furniture', 'Crockery Units', 'crockery-units', 40),
    ('kitchen-and-dining-furniture', 'Kitchen Trolleys', 'kitchen-trolleys', 50)
) AS sub(parent_slug, name, slug, sort_order)
INNER JOIN public.furniture_categories AS p ON p.slug = sub.parent_slug
ON CONFLICT (slug) DO NOTHING;

COMMIT;
