export type FeatureIconId = "sparkles" | "palette" | "wallet" | "sofa";

export interface PersonalizedFeature {
  readonly id: string;
  readonly title: string;
  readonly description: string;
  readonly icon: FeatureIconId;
}
