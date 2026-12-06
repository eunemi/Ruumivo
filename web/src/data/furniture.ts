import type {
  FurnitureHotspot,
  FurnitureProduct,
  ShopRoomVisual,
} from "@/types/furniture";

export const SHOP_ROOM_VISUAL: ShopRoomVisual = {
  src: "/images/furniture/shop-room.jpg",
  alt: "Warm editorial living room featuring a beige oak-framed sofa, solid natural oak coffee table, and brushed brass floor lamp on a woven jute rug",
  width: 1200,
  height: 896,
};

/**
 * Illustrative sample furniture catalog records structured for future API replacement.
 * Prices and items are fictional demonstration examples, not live vendor inventory.
 */
export const FEATURED_FURNITURE_PRODUCTS: ReadonlyArray<FurnitureProduct> = [
  {
    id: "prod-luna-fabric-sofa",
    slug: "luna-fabric-sofa",
    name: "Luna Fabric Sofa",
    category: "Sofa",
    description:
      "Three-seater tailored fabric sofa anchored by an exposed natural wood base frame.",
    price: 32999,
    currency: "INR",
    material: "Premium fabric and wooden frame",
    color: "Warm Beige",
    imageSrc: "/images/furniture/luna-fabric-sofa.jpg",
    imageAlt:
      "Studio photograph of the Luna Fabric Sofa in warm beige upholstery with a natural wood frame",
    status: "illustrative",
  },
  {
    id: "prod-terra-oak-coffee-table",
    slug: "terra-oak-coffee-table",
    name: "Terra Oak Coffee Table",
    category: "Coffee Table",
    description:
      "Low-profile coffee table crafted in solid oak with softly rounded edges and slab legs.",
    price: 8499,
    currency: "INR",
    material: "Oak wood",
    color: "Natural Oak",
    imageSrc: "/images/furniture/terra-oak-coffee-table.jpg",
    imageAlt:
      "Studio photograph of the Terra Oak Coffee Table with rounded corners and natural oak grain",
    status: "illustrative",
  },
  {
    id: "prod-aura-floor-lamp",
    slug: "aura-floor-lamp",
    name: "Aura Floor Lamp",
    category: "Lighting",
    description:
      "Slender brushed brass standing lamp topped with a warm textured fabric drum shade.",
    price: 4299,
    currency: "INR",
    material: "Metal and fabric",
    color: "Warm Brass",
    imageSrc: "/images/furniture/aura-floor-lamp.jpg",
    imageAlt:
      "Studio photograph of the Aura Floor Lamp with brushed warm brass stem and cream fabric shade",
    status: "illustrative",
  },
];

/**
 * Manually calibrated percentage coordinates matching SHOP_ROOM_VISUAL (1200x896).
 */
export const ROOM_FURNITURE_HOTSPOTS: ReadonlyArray<FurnitureHotspot> = [
  {
    id: "hotspot-luna-sofa",
    productId: "prod-luna-fabric-sofa",
    xPercent: 26,
    yPercent: 56,
    popoverPlacement: "top",
    label: "Inspect Luna Fabric Sofa",
  },
  {
    id: "hotspot-terra-table",
    productId: "prod-terra-oak-coffee-table",
    xPercent: 50,
    yPercent: 74,
    popoverPlacement: "bottom",
    label: "Inspect Terra Oak Coffee Table",
  },
  {
    id: "hotspot-aura-lamp",
    productId: "prod-aura-floor-lamp",
    xPercent: 85,
    yPercent: 33,
    popoverPlacement: "top",
    label: "Inspect Aura Floor Lamp",
  },
];
