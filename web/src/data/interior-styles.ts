import type { InteriorStyle } from "@/types/interior-style";

/**
 * Curated Ruumivo interior design styles for the landing showcase.
 * Structured to match future catalog/API records without requiring component changes.
 */
export const INTERIOR_STYLES: ReadonlyArray<InteriorStyle> = [
  {
    id: "style-modern-indian",
    slug: "modern-indian",
    name: "Modern Indian",
    description: "Rooted in tradition. Refined for today.",
    category: "indian",
    imageSrc: "/images/styles/modern-indian.jpg",
    imageAlt:
      "Modern Indian living room with natural teakwood and woven cane chairs, a linen sofa with handloom cushions, warm brass lamp, and limewashed walls",
  },
  {
    id: "style-scandinavian",
    slug: "scandinavian",
    name: "Scandinavian",
    description: "Simple, bright, and beautifully functional.",
    category: "international",
    imageSrc: "/images/styles/scandinavian.jpg",
    imageAlt:
      "Bright Scandinavian living room with light oak furniture, neutral off-white textiles, soft daylight through tall windows, and minimal ceramic decor",
  },
  {
    id: "style-japandi",
    slug: "japandi",
    name: "Japandi",
    description: "Japanese serenity meets Scandinavian simplicity.",
    category: "international",
    imageSrc: "/images/styles/japandi.jpg",
    imageAlt:
      "Peaceful Japandi living room with low-profile oak seating, muted earthy plaster walls, sculptural stoneware vase, and soft diffused daylight",
  },
  {
    id: "style-bohemian",
    slug: "bohemian",
    name: "Bohemian",
    description: "Creative, expressive, and effortlessly cozy.",
    category: "international",
    imageSrc: "/images/styles/bohemian.jpg",
    imageAlt:
      "Warm Bohemian living room with a natural rattan armchair, layered woven and terracotta cushions, indoor plants, jute rug, and handcrafted accents",
  },
  {
    id: "style-contemporary",
    slug: "contemporary",
    name: "Contemporary",
    description: "Modern elegance for everyday living.",
    category: "international",
    imageSrc: "/images/styles/contemporary.jpg",
    imageAlt:
      "Refined Contemporary living room featuring a tailored ivory linen sofa, walnut and travertine coffee table, and sculptural brass lighting",
  },
  {
    id: "style-traditional-indian",
    slug: "traditional-indian",
    name: "Traditional Indian",
    description: "Timeless craftsmanship and cultural warmth.",
    category: "indian",
    imageSrc: "/images/styles/traditional-indian.jpg",
    imageAlt:
      "Traditional Indian living room with carved solid teak furniture, handloom textiles, antique brass urli bowl, woven dhurrie rug, and warm wooden archway",
  },
];
