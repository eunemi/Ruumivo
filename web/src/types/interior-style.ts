export type InteriorStyleCategory = "indian" | "international";

export interface InteriorStyle {
  readonly id: string;
  readonly slug: string;
  readonly name: string;
  readonly description: string;
  readonly category: InteriorStyleCategory;
  readonly imageSrc: string;
  readonly imageAlt: string;
}
