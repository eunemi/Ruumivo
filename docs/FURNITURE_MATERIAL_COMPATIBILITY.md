# Furniture Material, Texture & Finish Compatibility (`PART 14.5`)

`MaterialCompatibilityService` ([appearance.py](file:///home/rudra/Music/arya%20yadav%20project/api/app/ai/customization/appearance.py)) validates proposed **visual** appearance combinations deterministically without creating a duplicate material database (aligns with `public.furniture_attribute_definitions` codes `color`, `material`, `texture`, `finish`).

## Supported Visual Option Sets (Illustrative Only)
- **Color collections (14 approved presets + validated `#RRGGBB` custom HEX):** `neutral`, `warm`, `cool`, `earthy`, `pastel`, `bold`.
- **Materials (12):** `wood`, `engineered_wood`, `metal`, `glass`, `leather`, `fabric`, `velvet`, `linen`, `cotton`, `rattan`, `cane`, `bamboo`.
- **Textures (7):** `smooth`, `woven`, `ribbed`, `wood_grain`, `brushed`, `tufted`, `textured_fabric`.
- **Finishes (8):** `matte`, `satin`, `glossy`, `natural_wood`, `walnut`, `oak`, `painted`, `brushed_metal`.

## Compatibility Rules
| Material | Compatible Textures | Compatible Finishes |
| --- | --- | --- |
| `wood`, `engineered_wood` | `smooth`, `wood_grain`, `ribbed` | `matte`, `satin`, `glossy`, `natural_wood`, `walnut`, `oak`, `painted` |
| `metal` | `smooth`, `brushed`, `ribbed` | `matte`, `satin`, `glossy`, `painted`, `brushed_metal` |
| `glass` | `smooth`, `ribbed` | `glossy`, `matte` |
| `leather` | `smooth`, `tufted`, `textured_fabric` | `matte`, `satin` |
| `fabric`, `velvet`, `linen`, `cotton` | `smooth`, `woven`, `tufted`, `textured_fabric`, `ribbed` (subset per fabric) | `matte` (`velvet` also allows `satin`) |
| `rattan`, `cane`, `bamboo` | `woven`, `ribbed` (`bamboo` also allows `smooth`) | `matte`, `satin`, `natural_wood` |

Category-level guards reject incompatible materials (e.g., `glass` on `sofa` raises `400 INCOMPATIBLE_MATERIAL_CATEGORY`). Incompatible texture/finish pairs raise `400 INCOMPATIBLE_MATERIAL_TEXTURE` / `400 INCOMPATIBLE_MATERIAL_FINISH` and are disabled with `(N/A)` labels in `MaterialSwatchGrid`.

> **Disclaimer:** Compatibility rules govern Ruumivo visual customization prompts only and do not guarantee real-world manufacturing feasibility or structural safety.
