"""Approved interior style definitions grounded directly in supabase/seed.sql."""

from __future__ import annotations

from typing import Protocol
from uuid import UUID

from app.ai.prompt_engine.schemas import (
    CatalogStyleRecord,
    StyleCategory,
    StyleProfileDefinition,
)
from app.core.errors import InvalidInteriorStyleError

STYLE_DEFINITION_VERSION = "2026-12-17.1"

# Static non-stereotyped design profiles keyed strictly by the 24 seeded public.interior_styles slugs.
_STYLE_PROFILE_SPEC_TABLE: dict[str, dict[str, object]] = {
    "modern-indian": {
        "name": "Modern Indian",
        "category": "Indian",
        "description": "Clean contemporary silhouettes paired with warm teakwood, woven cane, brass highlights, and handloom textiles.",
        "palette": ("#F8F6F0", "#C58B70", "#465442", "#8A5C3A", "#C7A46B"),
        "furniture": ("Streamlined solid teak seating frames", "Woven cane-backed accent armchairs", "Low timber media or coffee table"),
        "materials": ("Teakwood", "Woven cane", "Handloom cotton upholstery", "Brushed antique brass"),
        "lighting": ("Warm fabric-shaded lamps", "Soft concealed ambient glow"),
        "decorative": ("Handwoven cotton dhurrie rug", "Brass vessel accents", "Framed textile or botanical art"),
        "spatial": ("Uncluttered walkways balancing modern seating proportions with artisanal texture.",),
        "avoid": ("Ornate oversized palace carvings", "Overly crowded souvenir shelves"),
    },
    "traditional-indian": {
        "name": "Traditional Indian",
        "category": "Indian",
        "description": "Timeless carved solid wood, heritage craft motifs, antique brass accents, and rich artisanal weaves.",
        "palette": ("#F4ECE0", "#8A5C3A", "#A64B3C", "#465442", "#C79E4C"),
        "furniture": ("Turned-leg dark timber seating", "Carved wood console or side tables", "Upholstered bolsters and cushions"),
        "materials": ("Carved solid wood", "Handspun silk or cotton weaves", "Aged brass metalwork", "Stone accents"),
        "lighting": ("Warm pendant lanterns", "Soft golden table lamps"),
        "decorative": ("Intricate woven carpets", "Jali wood panel accents", "Hammered brass planters"),
        "spatial": ("Symmetric anchoring around main seating with grounded heritage craftsmanship.",),
        "avoid": ("Stark cold chrome finishes", "Ultra-futuristic glossy plastics"),
    },
    "rajasthani": {
        "name": "Rajasthani",
        "category": "Indian",
        "description": "Sunlit desert palettes, arched architectural details, block-printed textiles, and handcrafted bone-inlay or carved wood.",
        "palette": ("#F7EFE2", "#D69E73", "#9F5038", "#D9A441", "#5E6B52"),
        "furniture": ("Low charpai-inspired accent bench", "Handcrafted inlaid or carved side table", "Spacious cotton-upholstered sofa"),
        "materials": ("Sandstone-toned finishes", "Hand-block-printed cotton", "Carved sheesham or mango wood"),
        "lighting": ("Perforated brass or warm glass sconces", "Soft golden ambient illumination"),
        "decorative": ("Block-printed cushions and drapery", "Terracotta planters", "Subtle arch motif mirror frame"),
        "spatial": ("Keep center circulation open while layering textured crafts safely on movable items.",),
        "avoid": ("Altering existing room walls into fake palaces", "Dark fluorescent lighting"),
    },
    "south-indian": {
        "name": "South Indian",
        "category": "Indian",
        "description": "Warm rosewood and teak joinery, Athangudi-inspired patterned floors, brass lamps, and breathable cotton upholstery.",
        "palette": ("#F6F1E6", "#6A3E2A", "#4F6B54", "#C89A3D", "#C86B4B"),
        "furniture": ("Rosewood or teak slatted sofa", "Low wooden swing-inspired bench or cane chair", "Compact timber center table"),
        "materials": ("Dark teak and rosewood tones", "Breathable organic cotton", "Natural cane", "Warm brass hardware"),
        "lighting": ("Warm downward pendant fixtures", "Gentle brass accent table lamps"),
        "decorative": ("Traditional brass urn or planters", "Woven grass or cotton mats", "Lush broadleaf indoor greens"),
        "spatial": ("Preserve breezy cross-ventilation feel and clear walkways.",),
        "avoid": ("Heavy synthetic velvets", "Cool steel industrial furniture"),
    },
    "kerala-inspired": {
        "name": "Kerala-inspired",
        "category": "Indian",
        "description": "Airy tropical woodwork, slatted timber warmth, natural terracotta, indoor greenery, and serene courtyard proportions.",
        "palette": ("#F8F5EE", "#7E4E32", "#4B6344", "#B86E52", "#E6DFD1"),
        "furniture": ("Slatted timber armchair frames", "Clean cane-insert sideboard", "Low breathable cotton seating"),
        "materials": ("Seasoned warm timber", "Woven rattan and cane", "Matte clay and terracotta", "Ivory handloom cotton"),
        "lighting": ("Abundant soft diffused daylight feel", "Warm timber-and-linen lamps"),
        "decorative": ("Abundant potted tropical indoor plants", "Handwoven natural fiber rugs", "Subtle brass bowls"),
        "spatial": ("Maintain open airy floor sightlines toward existing windows and balcony openings.",),
        "avoid": ("Heavy blackout wall paneling", "Bulky overstuffed leather recliners"),
    },
    "contemporary-indian": {
        "name": "Contemporary Indian",
        "category": "Indian",
        "description": "Restrained architectural geometry softened by Indian marble, brushed brass, and understated regional craft.",
        "palette": ("#F5F3EE", "#2F342E", "#B5905B", "#7A6A58", "#D7CFC2"),
        "furniture": ("Low-profile tailored fabric sofa", "Minimal marble-topped wood coffee table", "Sculptural upholstered lounge chair"),
        "materials": ("Honed natural marble look", "Matte walnut or teak veneer", "Linen upholstery", "Brushed brass details"),
        "lighting": ("Architectural recessed warmth", "Sculptural minimalist brass lighting"),
        "decorative": ("Curated large textile artwork", "Monochrome ceramic vessels", "Minimal woven rug"),
        "spatial": ("Refined asymmetric elegance prioritizing clean geometry and visual calm.",),
        "avoid": ("Cluttered folk bric-a-brac", "Glossy laminate glitter"),
    },
    "indian-bohemian": {
        "name": "Indian Bohemian",
        "category": "Indian",
        "description": "Expressive layered dhurries, terracotta hues, rattan seating, folk artistry, and curated handcrafted accents.",
        "palette": ("#F8F2E7", "#C56E50", "#D19A45", "#4E6851", "#7B4F3B"),
        "furniture": ("Relaxed textured sofa with mixed cushions", "Woven rattan accent seating", "Reclaimed wood coffee table"),
        "materials": ("Woven rattan", "Printed and embroidered cotton", "Terracotta clay", "Mango wood"),
        "lighting": ("Textured woven rattan pendant", "Warm amber ambient string or floor lamp"),
        "decorative": ("Layered patterned rugs", "Ceramic planters with trailing greens", "Handcrafted wall hangings"),
        "spatial": ("Curated layered textiles grounded cleanly without blocking doorways or circulation.",),
        "avoid": ("Chaotic stacked floor mess", "Cold office minimalism"),
    },
    "scandinavian": {
        "name": "Scandinavian",
        "category": "International",
        "description": "Bright, clutter-free spaces defined by pale oak, soft daylight, functional forms, and cozy tactile textiles.",
        "palette": ("#FAF9F5", "#E9E4DA", "#C9B393", "#7F867B", "#313631"),
        "furniture": ("Light pale oak slender-legged sofa", "Functional clean-lined storage credenza", "Curved timber dining or lounge chair"),
        "materials": ("Pale bleached oak", "Soft wool and linen blends", "Matte ceramics", "Sheer white cotton curtains"),
        "lighting": ("Maximized natural daylight feel", "Minimal matte pendant and warm floor lamp"),
        "decorative": ("Textured wool throw", "Simple ceramic vases", "Low-pile neutral woven rug"),
        "spatial": ("Unobstructed light paths and crisp functional clearances.",),
        "avoid": ("Ornate heavy dark mahogany", "Visual clutter on open floors"),
    },
    "japandi": {
        "name": "Japandi",
        "category": "International",
        "description": "Quiet harmony of Japanese craftsmanship and Scandinavian simplicity with low-profile timber and earthy neutrals.",
        "palette": ("#F5F1E8", "#DCD4C6", "#8B7355", "#465442", "#2D2E2A"),
        "furniture": ("Low-profile timber platform seating", "Minimalist slatted wood console", "Clean sculpted wood coffee table"),
        "materials": ("Warm ash and smoked oak", "Raw undyed linen", "Handthrown stoneware", "Woven paper or rice texture"),
        "lighting": ("Soft diffused rice-paper-like pendant", "Quiet pools of warm evening light"),
        "decorative": ("Single sculptural branch in ceramic vase", "Clean flatwoven wool rug", "Uncluttered serene surfaces"),
        "spatial": ("Generous negative space and calm horizontal lines respecting room openings.",),
        "avoid": ("Bright neon prints", "Excessive knickknacks or ornate trim"),
    },
    "japanese-zen": {
        "name": "Japanese Zen",
        "category": "International",
        "description": "Meditative spatial balance built around natural cedar, shoji-inspired filtered light, stone textures, and stillness.",
        "palette": ("#F4EFE6", "#C8B89E", "#7B6B58", "#505A4B", "#2B2B28"),
        "furniture": ("Low minimalist timber frame", "Built-in-look quiet floor cushions or bench", "Low cedar table"),
        "materials": ("Natural cedar-toned wood", "Woven tatami-like texture", "Natural stone", "Textured linen"),
        "lighting": ("Soft filtered screen light", "Low warm floor-level accent lamp"),
        "decorative": ("Minimal bonsai or sculptural green", "Quiet stone tray", "Soft neutral drapery"),
        "spatial": ("Deep floor calmness with minimal visual obstructions.",),
        "avoid": ("Overstuffed bulky sectionals", "High-contrast glossy surfaces"),
    },
    "mediterranean": {
        "name": "Mediterranean",
        "category": "International",
        "description": "Limewashed plaster walls, warm terracotta, arched openings, natural linen, and sun-washed timber furniture.",
        "palette": ("#F9F6EE", "#E6D9C5", "#C58B70", "#6B8270", "#5D748B"),
        "furniture": ("Slipcovered relaxed linen sofa", "Rustic whitewashed timber table", "Woven rush seating accents"),
        "materials": ("Matte limewash plaster look", "Sun-washed wood", "Raw terracotta", "Washed linen textiles"),
        "lighting": ("Warm sunlight atmosphere", "Ceramic or woven natural pendant lighting"),
        "decorative": ("Large terracotta planters with olive-like greens", "Patterned ceramic accent bowls", "Breezy sheer drapes"),
        "spatial": ("Light, tactile comfort flowing toward natural light openings.",),
        "avoid": ("Hard chrome office accents", "Altering non-arched existing structural doors forcibly"),
    },
    "contemporary": {
        "name": "Contemporary",
        "category": "International",
        "description": "Refined everyday elegance combining tailored upholstery, sculptural lighting, natural stone, and crisp lines.",
        "palette": ("#F8F6F0", "#DED8CE", "#74766F", "#222521", "#B08D6A"),
        "furniture": ("Tailored clean-lined upholstery", "Stone and timber nested coffee tables", "Refined accent chair"),
        "materials": ("Smooth matte upholstery", "Honed travertine/stone finish", "Smoked timber", "Brushed metal accents"),
        "lighting": ("Sculptural contemporary fixture", "Balanced warm ambient sconces or lamps"),
        "decorative": ("Large abstract canvas art", "Textured neutral area rug", "Layered throw cushions"),
        "spatial": ("Balanced conversational layout preserving clean sightlines and circulation.",),
        "avoid": ("Distressed shabby paint", "Dated heavy floral drapes"),
    },
    "industrial": {
        "name": "Industrial",
        "category": "International",
        "description": "Honest raw textures of exposed brick, concrete, blackened steel, reclaimed wood, and warm utilitarian lighting.",
        "palette": ("#E8E3DC", "#8F8B84", "#4A4844", "#8D5A3E", "#232422"),
        "furniture": ("Clean steel-and-wood console", "Structured leather-like or charcoal fabric sofa", "Reclaimed timber coffee table"),
        "materials": ("Matte blackened steel accents", "Reclaimed warm timber", "Textured plaster/concrete finish", "Cognac upholstery"),
        "lighting": ("Warm filament pendant fixtures", "Articulated metal task or floor lamp"),
        "decorative": ("Framed monochrome photography", "Low-pile geometric rug", "Matte black planters"),
        "spatial": ("Keep utilitarian clean geometry without knocking down interior walls.",),
        "avoid": ("Romantic pastel ruffles", "Pretend crumbling structural damage"),
    },
    "mid-century-modern": {
        "name": "Mid-century Modern",
        "category": "International",
        "description": "Iconic tapered-leg walnut pieces, clean organic curves, warm statement lighting, and balanced retro accents.",
        "palette": ("#F7F3EA", "#7E5238", "#D08D4E", "#4D6853", "#2D312C"),
        "furniture": ("Tapered-leg walnut credenza", "Tufted clean-silhouette sofa", "Curved organic wood lounge chair"),
        "materials": ("Oiled walnut finish", "Textured woven wool upholstery", "Warm brass globe details", "Matte ceramics"),
        "lighting": ("Sculptural warm globe pendant or floor lamp", "Soft upward wall wash"),
        "decorative": ("Geometric flatwoven rug", "Mid-century framed print", "Architectural indoor plant"),
        "spatial": ("Showcase sleek leggy silhouettes leaving floor planes visibly open.",),
        "avoid": ("Skirted bulky Victorian sofas", "Baroque gilt trim"),
    },
    "coastal": {
        "name": "Coastal",
        "category": "International",
        "description": "Breezy sunlit rooms anchored by bleached oak, woven seagrass, crisp ivory cotton, and soft oceanic neutrals.",
        "palette": ("#FAF9F4", "#ECE6DA", "#C7B293", "#7F99A8", "#5A6B5C"),
        "furniture": ("Crisp cotton slipcovered sofa", "Whitewashed timber table", "Woven seagrass or cane chair"),
        "materials": ("Bleached oak", "Woven seagrass and jute", "Crisp cotton textiles", "Clear glass accents"),
        "lighting": ("Bright sunlit ambient aesthetic", "Woven basket pendant or ceramic table lamp"),
        "decorative": ("Layered jute rug", "Light billowing linen curtains", "Simple coastal botanicals"),
        "spatial": ("Keep window areas bright and airy without bulky visual barriers.",),
        "avoid": ("Theme-park anchor/nautical clichés", "Heavy dark velvet"),
    },
    "rustic": {
        "name": "Rustic",
        "category": "International",
        "description": "Grounded character featuring weathered solid timber, textured stone, handcrafted pottery, and warm earthy tones.",
        "palette": ("#F3ECE0", "#8C6546", "#6A6358", "#B37E5D", "#3C352E"),
        "furniture": ("Sturdy grained wood table", "Textured natural-weave sofa", "Handcrafted timber bench"),
        "materials": ("Brushed solid timber", "Rough-honed stone texture", "Thick woven wool/linen", "Oil-rubbed iron hardware"),
        "lighting": ("Warm lantern or matte black sconces", "Cozy golden accent lamps"),
        "decorative": ("Handthrown pottery vessels", "Textured wool rug", "Earthy botanical accents"),
        "spatial": ("Anchor movable pieces warmly around room center while maintaining safe walkways.",),
        "avoid": ("Ultra-gloss acrylics", "Synthetic neon hues"),
    },
    "farmhouse": {
        "name": "Farmhouse",
        "category": "International",
        "description": "Inviting timber tables, paneled detailing, matte black hardware, linen slipcovers, and timeless practical charm.",
        "palette": ("#FAF8F2", "#E6DFD3", "#8E6E4E", "#5A6857", "#2B2D2A"),
        "furniture": ("Soft linen slipcovered sofa", "Substantial warm wood table", "Practical timber sideboard"),
        "materials": ("Natural grained timber", "Washed ivory linen", "Matte black iron hardware", "Ceramic vessels"),
        "lighting": ("Warm matte-metal pendant", "Fabric-shaded wooden table lamp"),
        "decorative": ("Cozy plaid or striped cushions", "Layered jute and cotton rug", "Wreath or greenery accent"),
        "spatial": ("Practical comfortable spacing keeping everyday paths clear.",),
        "avoid": ("Stark high-tech glossy panels", "Overcrowded country signage text"),
    },
    "cozy": {
        "name": "Cozy",
        "category": "Aesthetic",
        "description": "Intimate layered seating, warm ambient lamps, tactile throws, and gentle color tones built for everyday comfort.",
        "palette": ("#F8F4EC", "#EAE0D0", "#C49576", "#6B7462", "#3A3732"),
        "furniture": ("Deep plush fabric seating", "Rounded warm timber coffee table", "Soft upholstered ottoman"),
        "materials": ("Soft chenille and cotton textiles", "Warm matte oak or walnut", "Chunky knit wool"),
        "lighting": ("Multiple low warm table and floor lamps", "Soft golden indirect light"),
        "decorative": ("Layered plush rug", "Soft throw blankets", "Warm-toned ceramic accents"),
        "spatial": ("Group seating close for warmth while respecting doors and circulation.",),
        "avoid": ("Harsh overhead cold white glare", "Sharp cold chrome edges"),
    },
    "dark-academia": {
        "name": "Dark Academia",
        "category": "Aesthetic",
        "description": "Moody walnut bookcases, deep olive and espresso hues, brass reading lamps, tweed textures, and timeless character.",
        "palette": ("#2C2621", "#465442", "#6A4E3B", "#C5B49A", "#A6874E"),
        "furniture": ("Rich dark walnut shelving and desk/tables", "Tufted deep olive or espresso seating", "Classic reading armchair"),
        "materials": ("Dark walnut finish", "Textured tweed and wool fabrics", "Aged brass hardware", "Warm toned leather-like accents"),
        "lighting": ("Warm brass desk or library reading lamps", "Moody atmospheric shadows balanced safely"),
        "decorative": ("Curated framed vintage-style art", "Rich patterned traditional rug", "Stacked books and ceramics"),
        "spatial": ("Rich moody atmosphere without obscuring doors, ceilings, or room depth.",),
        "avoid": ("Neon lights", "Removing windows to make the room pitch black"),
    },
    "cottagecore": {
        "name": "Cottagecore",
        "category": "Aesthetic",
        "description": "Nostalgic countryside warmth with vintage-inspired wood, soft botanical prints, ceramic vessels, and airy textiles.",
        "palette": ("#FAF7EE", "#E6DFCB", "#99AD8E", "#C89582", "#7E5D44"),
        "furniture": ("Soft curved vintage-inspired timber", "Gently upholstered linen armchair", "Compact cottage wooden side table"),
        "materials": ("Warm painted and stained wood", "Soft floral-or-linen cotton textiles", "Glazed stoneware"),
        "lighting": ("Pleated fabric lampshades", "Gentle natural window light aesthetic"),
        "decorative": ("Vases with dried or fresh botanicals", "Soft cotton curtains", "Delicate framed botanical prints"),
        "spatial": ("Light charming comfort leaving natural daylight openings clear.",),
        "avoid": ("Cold steel industrial racks", "Sleek black glass monoliths"),
    },
    "earthy": {
        "name": "Earthy",
        "category": "Aesthetic",
        "description": "Organic clay, olive, sand, and stone palettes paired with raw wood, woven fibers, and grounded natural finishes.",
        "palette": ("#F5F0E6", "#C58B70", "#465442", "#8E7A65", "#353732"),
        "furniture": ("Organic curved bouclé or linen sofa", "Solid raw timber coffee table", "Low ceramic or wood stools"),
        "materials": ("Terracotta clay tones", "Brushed natural timber", "Honed stone look", "Coarse organic linen and jute"),
        "lighting": ("Warm terracotta or woven pendant", "Soft amber accent illumination"),
        "decorative": ("Matte clay vessels", "Natural woven wall textile", "Lush terracotta planters"),
        "spatial": ("Grounded organic balance connecting textures across floor and walls.",),
        "avoid": ("Metallic chrome glitter", "Artificial neon accent strips"),
    },
    "soft-minimal": {
        "name": "Soft Minimal",
        "category": "Aesthetic",
        "description": "Calm uncluttered architecture softened by rounded upholstery, bouclé textures, warm plaster, and tonal neutrals.",
        "palette": ("#FAF8F3", "#EFE9DF", "#D8CFC1", "#8C8980", "#3B3C38"),
        "furniture": ("Low rounded neutral bouclé sofa", "Sculptural matte travertine-look table", "Minimalist oak accent chair"),
        "materials": ("Tactile warm bouclé", "Matte warm plaster walls", "Pale brushed timber", "Honed travertine finish"),
        "lighting": ("Soft diffused architectural cove feel", "Minimalist alabaster-like warm pendant"),
        "decorative": ("Single large textured monochrome canvas", "Plush tone-on-tone wool rug", "Minimal ceramic vessels"),
        "spatial": ("Spacious uncluttered quietude preserving every wall and window line cleanly.",),
        "avoid": ("Heavy visual busywork", "Clashing busy patterns"),
    },
    "nature-inspired": {
        "name": "Nature-inspired",
        "category": "Aesthetic",
        "description": "Biophilic indoor greenery, abundant daylight, sustainable timber, cane weaving, and breathable organic fabrics.",
        "palette": ("#F8F6F0", "#E8E4D9", "#5C7452", "#9A744E", "#2C332B"),
        "furniture": ("Open natural oak and cane seating", "Organic edge or curved wood tables", "Light woven accent seating"),
        "materials": ("FSC-inspired natural timber tones", "Woven cane", "Breathable organic linen and cotton", "Matte stoneware"),
        "lighting": ("Open daylight reflection", "Woven natural-fiber warm pendant"),
        "decorative": ("Abundant healthy indoor foliage planters", "Natural woven grass rug", "Botanical framed studies"),
        "spatial": ("Direct sightlines toward natural daylight windows and indoor greens.",),
        "avoid": ("Synthetic plastic foliage", "Opaque heavy window blockers"),
    },
    "warm-and-cozy": {
        "name": "Warm & Cozy",
        "category": "Aesthetic",
        "description": "Golden evening lighting, plush natural rugs, warm beige and terracotta accents, and deeply welcoming proportions.",
        "palette": ("#F8F2E8", "#EADBC8", "#C58B70", "#7D6249", "#2C2824"),
        "furniture": ("Welcoming deep textured sofa", "Warm timber coffee table", "Cozy accent armchair with throw"),
        "materials": ("Warm brushed wood", "Soft textured cotton/wool", "Terracotta ceramic", "Warm brushed brass"),
        "lighting": ("Layered warm golden ambient lamps", "Soft glowing corner floor lighting"),
        "decorative": ("Plush layered area rug", "Warm terracotta accent cushions", "Textured linen curtains"),
        "spatial": ("Inviting conversation grouping keeping clear entry and window paths.",),
        "avoid": ("Sterile cold fluorescent white light", "Hard stark metallic furniture"),
    },
}


class InteriorStyleCatalogSource(Protocol):
    """Abstract lookup boundary allowing DB repository or seeded test catalog injection."""

    def get_by_id(self, style_id: UUID) -> CatalogStyleRecord | None: ...

    def get_by_slug(self, slug: str) -> CatalogStyleRecord | None: ...


class SeededInteriorStyleCatalog:
    """In-memory catalog grounded strictly in the 24 approved styles from supabase/seed.sql."""

    def __init__(
        self,
        records: tuple[CatalogStyleRecord, ...] | None = None,
    ) -> None:
        self._by_slug: dict[str, CatalogStyleRecord] = {}
        self._by_id: dict[UUID, CatalogStyleRecord] = {}

        if records is None:
            for idx, (slug, entry) in enumerate(_STYLE_PROFILE_SPEC_TABLE.items(), start=1):
                rec = CatalogStyleRecord(
                    id=UUID(f"00000000-0000-4000-8000-{idx:012d}"),
                    slug=slug,
                    name=str(entry["name"]),
                    description=str(entry["description"]),
                    category=entry["category"],  # type: ignore[arg-type]
                    is_active=True,
                )
                self._by_slug[slug] = rec
                if rec.id is not None:
                    self._by_id[rec.id] = rec
        else:
            for rec in records:
                slug = rec.slug.lower()
                self._by_slug[slug] = rec
                if rec.id is not None:
                    self._by_id[rec.id] = rec

    def get_by_id(self, style_id: UUID) -> CatalogStyleRecord | None:
        return self._by_id.get(style_id)

    def get_by_slug(self, slug: str) -> CatalogStyleRecord | None:
        return self._by_slug.get(slug.strip().lower())


def resolve_approved_style_profile(
    *,
    style_id: UUID | None,
    style_slug: str | None,
    catalog: InteriorStyleCatalogSource,
) -> StyleProfileDefinition:
    """Resolves an active approved catalog record and enriches it cleanly without inventing styles."""
    record: CatalogStyleRecord | None = None
    if style_id is not None:
        record = catalog.get_by_id(style_id)
        if record is None and style_slug is None:
            raise InvalidInteriorStyleError()
    if record is None and style_slug is not None:
        record = catalog.get_by_slug(style_slug)

    if record is None:
        raise InvalidInteriorStyleError()

    if not record.is_active:
        raise InvalidInteriorStyleError(
            message="Selected interior style is inactive and cannot be used for new designs."
        )

    if (
        style_id is not None
        and style_slug is not None
        and record.slug.lower() != style_slug.strip().lower()
    ):
        raise InvalidInteriorStyleError(
            message="Specified interior_style_id does not match interior_style_slug."
        )

    spec = _STYLE_PROFILE_SPEC_TABLE.get(record.slug.lower())
    if spec is None:
        raise InvalidInteriorStyleError(
            message="Selected interior style has no approved prompt definition."
        )

    return StyleProfileDefinition(
        style_definition_version=STYLE_DEFINITION_VERSION,
        slug=record.slug.lower(),
        name=record.name,
        category=record.category,
        catalog_description=record.description,
        characteristic_palette=tuple(spec["palette"]),  # type: ignore[arg-type]
        furniture_characteristics=tuple(spec["furniture"]),  # type: ignore[arg-type]
        common_materials=tuple(spec["materials"]),  # type: ignore[arg-type]
        lighting_characteristics=tuple(spec["lighting"]),  # type: ignore[arg-type]
        decorative_elements=tuple(spec["decorative"]),  # type: ignore[arg-type]
        spatial_principles=tuple(spec["spatial"]),  # type: ignore[arg-type]
        visual_avoidances=tuple(spec["avoid"]),  # type: ignore[arg-type]
    )


def list_supported_approved_style_slugs() -> tuple[str, ...]:
    """Returns canonical sorted tuple of the 24 approved style slugs from supabase/seed.sql."""
    return tuple(_STYLE_PROFILE_SPEC_TABLE.keys())
