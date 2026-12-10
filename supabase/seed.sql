-- Ruumivo Development Seed Data
-- Intended ONLY for local/development environments (e.g., via `supabase db reset`).
-- Never execute development seed data blindly against production without reviewing state.
--
-- Note: image_path intentionally remains NULL until private/curated Supabase Storage buckets
-- and approved brand style assets are configured. No image paths or external URLs are fabricated.

INSERT INTO public.interior_styles (
  slug,
  name,
  description,
  category,
  image_path,
  is_active,
  sort_order
)
VALUES
  -- Indian styles
  (
    'modern-indian',
    'Modern Indian',
    'Clean contemporary silhouettes paired with warm teakwood, woven cane, brass highlights, and handloom textiles.',
    'Indian',
    NULL,
    true,
    10
  ),
  (
    'traditional-indian',
    'Traditional Indian',
    'Timeless carved solid wood, heritage craft motifs, antique brass accents, and rich artisanal weaves.',
    'Indian',
    NULL,
    true,
    20
  ),
  (
    'rajasthani',
    'Rajasthani',
    'Sunlit desert palettes, arched architectural details, block-printed textiles, and handcrafted bone-inlay or carved wood.',
    'Indian',
    NULL,
    true,
    30
  ),
  (
    'south-indian',
    'South Indian',
    'Warm rosewood and teak joinery, Athangudi-inspired patterned floors, brass lamps, and breathable cotton upholstery.',
    'Indian',
    NULL,
    true,
    40
  ),
  (
    'kerala-inspired',
    'Kerala-inspired',
    'Airy tropical woodwork, slatted timber warmth, natural terracotta, indoor greenery, and serene courtyard proportions.',
    'Indian',
    NULL,
    true,
    50
  ),
  (
    'contemporary-indian',
    'Contemporary Indian',
    'Restrained architectural geometry softened by Indian marble, brushed brass, and understated regional craft.',
    'Indian',
    NULL,
    true,
    60
  ),
  (
    'indian-bohemian',
    'Indian Bohemian',
    'Expressive layered dhurries, terracotta hues, rattan seating, folk artistry, and curated handcrafted accents.',
    'Indian',
    NULL,
    true,
    70
  ),

  -- International styles
  (
    'scandinavian',
    'Scandinavian',
    'Bright, clutter-free spaces defined by pale oak, soft daylight, functional forms, and cozy tactile textiles.',
    'International',
    NULL,
    true,
    80
  ),
  (
    'japandi',
    'Japandi',
    'Quiet harmony of Japanese craftsmanship and Scandinavian simplicity with low-profile timber and earthy neutrals.',
    'International',
    NULL,
    true,
    90
  ),
  (
    'japanese-zen',
    'Japanese Zen',
    'Meditative spatial balance built around natural cedar, shoji-inspired filtered light, stone textures, and stillness.',
    'International',
    NULL,
    true,
    100
  ),
  (
    'mediterranean',
    'Mediterranean',
    'Limewashed plaster walls, warm terracotta, arched openings, natural linen, and sun-washed timber furniture.',
    'International',
    NULL,
    true,
    110
  ),
  (
    'contemporary',
    'Contemporary',
    'Refined everyday elegance combining tailored upholstery, sculptural lighting, natural stone, and crisp lines.',
    'International',
    NULL,
    true,
    120
  ),
  (
    'industrial',
    'Industrial',
    'Honest raw textures of exposed brick, concrete, blackened steel, reclaimed wood, and warm utilitarian lighting.',
    'International',
    NULL,
    true,
    130
  ),
  (
    'mid-century-modern',
    'Mid-century Modern',
    'Iconic tapered-leg walnut pieces, clean organic curves, warm statement lighting, and balanced retro accents.',
    'International',
    NULL,
    true,
    140
  ),
  (
    'coastal',
    'Coastal',
    'Breezy sunlit rooms anchored by bleached oak, woven seagrass, crisp ivory cotton, and soft oceanic neutrals.',
    'International',
    NULL,
    true,
    150
  ),
  (
    'rustic',
    'Rustic',
    'Grounded character featuring weathered solid timber, textured stone, handcrafted pottery, and warm earthy tones.',
    'International',
    NULL,
    true,
    160
  ),
  (
    'farmhouse',
    'Farmhouse',
    'Inviting timber tables, paneled detailing, matte black hardware, linen slipcovers, and timeless practical charm.',
    'International',
    NULL,
    true,
    170
  ),

  -- Aesthetic styles
  (
    'cozy',
    'Cozy',
    'Intimate layered seating, warm ambient lamps, tactile throws, and gentle color tones built for everyday comfort.',
    'Aesthetic',
    NULL,
    true,
    180
  ),
  (
    'dark-academia',
    'Dark Academia',
    'Moody walnut bookcases, deep olive and espresso hues, brass reading lamps, tweed textures, and timeless character.',
    'Aesthetic',
    NULL,
    true,
    190
  ),
  (
    'cottagecore',
    'Cottagecore',
    'Nostalgic countryside warmth with vintage-inspired wood, soft botanical prints, ceramic vessels, and airy textiles.',
    'Aesthetic',
    NULL,
    true,
    200
  ),
  (
    'earthy',
    'Earthy',
    'Organic clay, olive, sand, and stone palettes paired with raw wood, woven fibers, and grounded natural finishes.',
    'Aesthetic',
    NULL,
    true,
    210
  ),
  (
    'soft-minimal',
    'Soft Minimal',
    'Calm uncluttered architecture softened by rounded upholstery, bouclé textures, warm plaster, and tonal neutrals.',
    'Aesthetic',
    NULL,
    true,
    220
  ),
  (
    'nature-inspired',
    'Nature-inspired',
    'Biophilic indoor greenery, abundant daylight, sustainable timber, cane weaving, and breathable organic fabrics.',
    'Aesthetic',
    NULL,
    true,
    230
  ),
  (
    'warm-and-cozy',
    'Warm & Cozy',
    'Golden evening lighting, plush natural rugs, warm beige and terracotta accents, and deeply welcoming proportions.',
    'Aesthetic',
    NULL,
    true,
    240
  )
ON CONFLICT (slug) DO NOTHING;
