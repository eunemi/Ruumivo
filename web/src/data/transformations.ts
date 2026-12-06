import type { RoomCategory, RoomTransformation } from "@/types/transformation";

export const ROOM_FILTER_OPTIONS: ReadonlyArray<RoomCategory> = [
  "All Rooms",
  "Living Room",
  "Bedroom",
  "Home Office",
  "Dining Room",
];

/**
 * Curated conceptual room transformation examples for the landing gallery.
 * Structured to match future backend API payloads without UI changes.
 */
export const ROOM_TRANSFORMATIONS: ReadonlyArray<RoomTransformation> = [
  {
    id: "transform-living-room-modern-indian",
    slug: "living-room-modern-indian",
    roomType: "Living Room",
    title: "Warm Teak & Brass Living Room",
    interiorStyle: "Modern Indian",
    description:
      "Ordinary neutral walls and basic seating reimagined with natural teakwood, handloom cushions, warm brass accents, and layered lighting.",
    beforeImageSrc: "/images/transformations/living-room-before.jpg",
    afterImageSrc: "/images/transformations/living-room-after.jpg",
    beforeImageAlt:
      "Ordinary living room before redesign with plain off-white walls, stone tile floor, beige sofa, dark coffee table, back-left door, and bare right window",
    afterImageAlt:
      "Same living room redesigned in Modern Indian style with warm limewash walls, teak-frame ivory sofa, terracotta and olive handloom pillows, jute dhurrie rug, brass lamp, and framed textile art",
    previewStatus: "conceptual-preview",
    previewLabel: "Conceptual Design Preview",
  },
  {
    id: "transform-bedroom-japandi",
    slug: "bedroom-japandi",
    roomType: "Bedroom",
    title: "Serene Linen & Ash Bedroom",
    interiorStyle: "Japandi",
    description:
      "A standard bedroom softened with low-profile natural wood, earthy clay tones, wrinkled oatmeal linen, and warm ambient bedside lighting.",
    beforeImageSrc: "/images/transformations/bedroom-before.jpg",
    afterImageSrc: "/images/transformations/bedroom-after.jpg",
    beforeImageAlt:
      "Basic bedroom before redesign with plain off-white walls, oak floor, standard bed with white bedding, boxy nightstand, left window, and right door",
    afterImageAlt:
      "Same bedroom redesigned in Japandi style with muted clay-sand walls, low-profile oak platform bed, oatmeal linen bedding, glowing ceramic bedside lamp, sheer linen curtains, and minimalist plaster art",
    previewStatus: "conceptual-preview",
    previewLabel: "Conceptual Design Preview",
  },
  {
    id: "transform-home-office-scandinavian",
    slug: "home-office-scandinavian",
    roomType: "Home Office",
    title: "Daylit Oak & Linen Workspace",
    interiorStyle: "Scandinavian",
    description:
      "A bare desk setup transformed into an organized Scandinavian study with light oak shelving, ergonomic seating, and bright natural light.",
    beforeImageSrc: "/images/transformations/home-office-before.jpg",
    afterImageSrc: "/images/transformations/home-office-after.jpg",
    beforeImageAlt:
      "Basic home office before redesign with bare neutral walls, simple desk, black office chair, oak flooring, left window, and flush right door",
    afterImageAlt:
      "Same home office redesigned in Scandinavian style with light oak writing desk, oatmeal wool ergonomic chair, floating oak shelves, woven credenza, sheer curtain, and indoor olive tree",
    previewStatus: "conceptual-preview",
    previewLabel: "Conceptual Design Preview",
  },
  {
    id: "transform-dining-room-contemporary",
    slug: "dining-room-contemporary",
    roomType: "Dining Room",
    title: "Sculpted Walnut Dining Space",
    interiorStyle: "Contemporary",
    description:
      "An unadorned dining area elevated with a sculpted walnut table, upholstered chairs, linear brass-and-glass pendant lighting, and balanced neutrals.",
    beforeImageSrc: "/images/transformations/dining-room-before.jpg",
    afterImageSrc: "/images/transformations/dining-room-after.jpg",
    beforeImageAlt:
      "Ordinary dining room before redesign with plain neutral walls, dark rectangular table, four simple chairs, tall left window, and right cased doorway",
    afterImageAlt:
      "Same dining room redesigned in Contemporary style with warm ivory walls, sculpted walnut table, oatmeal linen chairs, brass-and-glass pendant chandelier, walnut sideboard, and sheer drapes",
    previewStatus: "conceptual-preview",
    previewLabel: "Conceptual Design Preview",
  },
];
