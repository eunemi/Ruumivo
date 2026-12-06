export type FurnitureCategory = "Sofa" | "Coffee Table" | "Lighting";

export type FurnitureProductStatus = "illustrative";

export interface FurnitureProduct {
  readonly id: string;
  readonly slug: string;
  readonly name: string;
  readonly category: FurnitureCategory;
  readonly description: string;
  readonly price: number;
  readonly currency: "INR";
  readonly material: string;
  readonly color: string;
  readonly imageSrc: string;
  readonly imageAlt: string;
  readonly status: FurnitureProductStatus;
}

export interface FurnitureHotspot {
  readonly id: string;
  readonly productId: string;
  readonly xPercent: number;
  readonly yPercent: number;
  readonly popoverPlacement?: "top" | "bottom";
  readonly label: string;
}

export interface ShopRoomVisual {
  readonly src: string;
  readonly alt: string;
  readonly width: number;
  readonly height: number;
}
