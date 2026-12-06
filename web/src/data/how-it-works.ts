import type {
  HowItWorksStep,
  RoomTransformationPreviewData,
  RoomUploadPreviewData,
  StyleSelectionPreviewData,
} from "@/types/how-it-works";

export const HOW_IT_WORKS_STEPS: ReadonlyArray<HowItWorksStep> = [
  {
    id: "upload",
    stepNumber: "01",
    title: "Upload Your Room",
    description:
      "Take a photo or upload an existing image of your space to get started.",
  },
  {
    id: "customize",
    stepNumber: "02",
    title: "Choose Your Style",
    description:
      "Personalize your room with interior styles, color palettes, and a budget that works for you.",
  },
  {
    id: "transform",
    stepNumber: "03",
    title: "See the Transformation",
    description:
      "Discover your AI-redesigned room and explore furniture that brings your vision to life.",
  },
];

export const ROOM_UPLOAD_PREVIEW_DATA: RoomUploadPreviewData = {
  imageSrc: "/images/hero-before.jpg",
  imageAlt:
    "Ordinary living room photograph prepared for upload with neutral walls, simple grey sofa, dark coffee table, and natural daylight from the left window",
  uploadLabel: "Upload Room Photo",
  fileName: "living-room-photo.jpg",
  fileMeta: "4:3 · 2.4 MB",
};

export const STYLE_SELECTION_PREVIEW_DATA: StyleSelectionPreviewData = {
  styleSlugs: ["modern-indian", "japandi", "contemporary"],
  selectedSlug: "modern-indian",
  paletteSwatches: [
    { label: "Warm Ivory", colorClass: "bg-background border border-border" },
    { label: "Soft Beige", colorClass: "bg-secondary border border-border" },
    { label: "Deep Olive", colorClass: "bg-primary" },
    { label: "Muted Terracotta", colorClass: "bg-accent" },
  ],
  budgetOptions: ["₹75,000", "₹1,50,000", "₹3,00,000"],
  selectedBudget: "₹1,50,000",
};

export const ROOM_TRANSFORMATION_PREVIEW_DATA: RoomTransformationPreviewData = {
  imageSrc: "/images/hero-after.jpg",
  imageAlt:
    "Redesigned living room sharing the same room perspective with warm limewash walls, linen curtains, oatmeal sofa, oak coffee table, jute rug, and warm lighting",
  badgeLabel: "AI Design Preview",
  styleLabel: "Modern Indian · Warm Neutrals",
  furnitureTags: ["Linen Sofa", "Oak Table", "Jute Rug"],
};
