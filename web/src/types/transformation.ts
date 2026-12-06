export type RoomType =
  | "Living Room"
  | "Bedroom"
  | "Home Office"
  | "Dining Room";

export type RoomCategory = "All Rooms" | RoomType;

export type TransformationPreviewStatus = "conceptual-preview";

export interface RoomTransformation {
  readonly id: string;
  readonly slug: string;
  readonly roomType: RoomType;
  readonly title: string;
  readonly interiorStyle: string;
  readonly description: string;
  readonly beforeImageSrc: string;
  readonly afterImageSrc: string;
  readonly beforeImageAlt: string;
  readonly afterImageAlt: string;
  readonly previewStatus: TransformationPreviewStatus;
  readonly previewLabel: string;
}
