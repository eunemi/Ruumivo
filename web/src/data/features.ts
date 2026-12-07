import type { PersonalizedFeature } from "@/types/feature";

/**
 * Planned Ruumivo platform capabilities showcased in the landing features section.
 */
export const PERSONALIZED_FEATURES: ReadonlyArray<PersonalizedFeature> = [
  {
    id: "feature-ai-makeovers",
    title: "AI-Powered Room Makeovers",
    description:
      "Reimagine your existing space with intelligent interior design concepts tailored to your room.",
    icon: "sparkles",
  },
  {
    id: "feature-personalized-styles",
    title: "Personalized Interior Styles",
    description:
      "Explore Indian and international aesthetics, colors, and materials that reflect your personality.",
    icon: "palette",
  },
  {
    id: "feature-budget-recommendations",
    title: "Budget-Friendly Recommendations",
    description:
      "Discover design ideas and furniture options that align with your preferred spending range.",
    icon: "wallet",
  },
  {
    id: "feature-furniture-discovery",
    title: "Furniture & Décor Discovery",
    description:
      "Find furniture, lighting, and decorative pieces inspired by your redesigned space.",
    icon: "sofa",
  },
];
