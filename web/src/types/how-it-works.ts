export type HowItWorksStepId = "upload" | "customize" | "transform";

export interface HowItWorksStep {
  readonly id: HowItWorksStepId;
  readonly stepNumber: string;
  readonly title: string;
  readonly description: string;
}

export interface RoomUploadPreviewData {
  readonly imageSrc: string;
  readonly imageAlt: string;
  readonly uploadLabel: string;
  readonly fileName: string;
  readonly fileMeta: string;
}

export interface StyleSelectionPreviewData {
  readonly styleSlugs: ReadonlyArray<string>;
  readonly selectedSlug: string;
  readonly paletteSwatches: ReadonlyArray<{
    readonly label: string;
    readonly colorClass: string;
  }>;
  readonly budgetOptions: ReadonlyArray<string>;
  readonly selectedBudget: string;
}

export interface RoomTransformationPreviewData {
  readonly imageSrc: string;
  readonly imageAlt: string;
  readonly badgeLabel: string;
  readonly styleLabel: string;
  readonly furnitureTags: ReadonlyArray<string>;
}
