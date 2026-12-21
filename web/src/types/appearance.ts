/**
 * Strict TypeScript contracts & illustrative presets mirroring
 * `api/app/ai/customization/appearance.py` (PART 14.5).
 * Selecting swatches NEVER initiates paid AI calls or alters the room image.
 */
import type { DesignRevisionStatus } from "@/types/customization";
import type { EditRequestStatus, ReplacementQualityOutcome } from "@/types/replacement";

export const APPEARANCE_EDIT_STAGES = [
  "validating_request",
  "preparing_source_image",
  "preparing_edit_region",
  "constructing_prompt",
  "editing_image",
  "validating_output",
  "evaluating_geometry",
  "evaluating_appearance",
  "persisting_revision",
  "completed",
] as const;

export type AppearanceOperationType =
  | "change_color"
  | "change_material"
  | "change_texture"
  | "change_finish";

export type ColorCollection =
  | "neutral"
  | "warm"
  | "cool"
  | "earthy"
  | "pastel"
  | "bold";

export type AppearanceEditStage = (typeof APPEARANCE_EDIT_STAGES)[number];

export interface ColorPalettePreset {
  readonly preset_id: string;
  readonly label: string;
  readonly hex_code: string;
  readonly collection: ColorCollection;
}

export interface AppearanceSwatchOption {
  readonly id: string;
  readonly label: string;
  readonly swatchHex?: string;
}

export const APPROVED_COLOR_PRESETS: ReadonlyArray<ColorPalettePreset> = [
  { preset_id: "warm-ivory", label: "Warm Ivory", hex_code: "#F8F6F0", collection: "neutral" },
  { preset_id: "soft-linen", label: "Soft Linen", hex_code: "#E8DFD1", collection: "neutral" },
  { preset_id: "sand-taupe", label: "Sand Taupe", hex_code: "#B8A894", collection: "neutral" },
  { preset_id: "charcoal", label: "Deep Charcoal", hex_code: "#2C2F2B", collection: "neutral" },
  { preset_id: "terracotta", label: "Muted Terracotta", hex_code: "#C58B70", collection: "warm" },
  { preset_id: "mustard-ochre", label: "Mustard Ochre", hex_code: "#C1923B", collection: "warm" },
  { preset_id: "slate-blue", label: "Slate Blue", hex_code: "#5C6F7E", collection: "cool" },
  { preset_id: "forest-teal", label: "Forest Teal", hex_code: "#2E5A54", collection: "cool" },
  { preset_id: "deep-olive", label: "Deep Olive", hex_code: "#465442", collection: "earthy" },
  { preset_id: "espresso", label: "Espresso Bark", hex_code: "#4A3728", collection: "earthy" },
  { preset_id: "sage-mist", label: "Sage Mist", hex_code: "#B7C4B6", collection: "pastel" },
  { preset_id: "dusty-rose", label: "Dusty Rose", hex_code: "#C9A6A1", collection: "pastel" },
  { preset_id: "emerald-ink", label: "Emerald Ink", hex_code: "#1F4E46", collection: "bold" },
  { preset_id: "burgundy", label: "Heritage Burgundy", hex_code: "#6D2E3A", collection: "bold" },
];

export const MATERIAL_SWATCH_OPTIONS: ReadonlyArray<AppearanceSwatchOption> = [
  { id: "wood", label: "Solid Wood", swatchHex: "#8B6240" },
  { id: "engineered_wood", label: "Engineered Wood", swatchHex: "#A07A57" },
  { id: "metal", label: "Metal", swatchHex: "#6C7278" },
  { id: "glass", label: "Glass", swatchHex: "#C9D8DC" },
  { id: "leather", label: "Leather", swatchHex: "#6E4632" },
  { id: "fabric", label: "Fabric", swatchHex: "#C7BEB2" },
  { id: "velvet", label: "Velvet", swatchHex: "#4F5D52" },
  { id: "linen", label: "Linen", swatchHex: "#DDD3C2" },
  { id: "cotton", label: "Cotton", swatchHex: "#E5DFD5" },
  { id: "rattan", label: "Rattan", swatchHex: "#BC9463" },
  { id: "cane", label: "Cane", swatchHex: "#CAA874" },
  { id: "bamboo", label: "Bamboo", swatchHex: "#C2A15F" },
];

export const TEXTURE_SWATCH_OPTIONS: ReadonlyArray<AppearanceSwatchOption> = [
  { id: "smooth", label: "Smooth" },
  { id: "woven", label: "Woven" },
  { id: "ribbed", label: "Ribbed" },
  { id: "wood_grain", label: "Wood Grain" },
  { id: "brushed", label: "Brushed" },
  { id: "tufted", label: "Tufted" },
  { id: "textured_fabric", label: "Textured Fabric" },
];

export const FINISH_SWATCH_OPTIONS: ReadonlyArray<AppearanceSwatchOption> = [
  { id: "matte", label: "Matte" },
  { id: "satin", label: "Satin" },
  { id: "glossy", label: "Glossy" },
  { id: "natural_wood", label: "Natural Wood" },
  { id: "walnut", label: "Walnut" },
  { id: "oak", label: "Oak" },
  { id: "painted", label: "Painted" },
  { id: "brushed_metal", label: "Brushed Metal" },
];

export const MATERIAL_COMPATIBLE_TEXTURES: Record<string, ReadonlyArray<string>> = {
  wood: ["smooth", "wood_grain", "ribbed"],
  engineered_wood: ["smooth", "wood_grain", "ribbed"],
  metal: ["smooth", "brushed", "ribbed"],
  glass: ["smooth", "ribbed"],
  leather: ["smooth", "tufted", "textured_fabric"],
  fabric: ["smooth", "woven", "tufted", "textured_fabric", "ribbed"],
  velvet: ["smooth", "tufted", "ribbed", "textured_fabric"],
  linen: ["woven", "textured_fabric", "smooth", "tufted"],
  cotton: ["woven", "textured_fabric", "smooth", "tufted"],
  rattan: ["woven", "ribbed"],
  cane: ["woven", "ribbed"],
  bamboo: ["woven", "smooth", "ribbed"],
};

export const MATERIAL_COMPATIBLE_FINISHES: Record<string, ReadonlyArray<string>> = {
  wood: ["matte", "satin", "glossy", "natural_wood", "walnut", "oak", "painted"],
  engineered_wood: ["matte", "satin", "glossy", "natural_wood", "walnut", "oak", "painted"],
  metal: ["matte", "satin", "glossy", "painted", "brushed_metal"],
  glass: ["glossy", "matte"],
  leather: ["matte", "satin"],
  fabric: ["matte"],
  velvet: ["matte", "satin"],
  linen: ["matte"],
  cotton: ["matte"],
  rattan: ["matte", "satin", "natural_wood"],
  cane: ["matte", "satin", "natural_wood"],
  bamboo: ["matte", "satin", "natural_wood"],
};

export interface AppearanceEditEstimateResponse {
  readonly operation_type: AppearanceOperationType;
  readonly operation_enabled: boolean;
  readonly provider_ready: boolean;
  readonly credit_cost: number | null;
  readonly pricing_note: string;
  readonly estimated_duration_note: string;
  readonly limitations_note: string;
  readonly color_disclaimer: string | null;
  readonly warnings: ReadonlyArray<string>;
}

export interface FurnitureAppearanceEditResponse {
  readonly edit_id: string;
  readonly customization_session_id: string;
  readonly source_revision_id: string;
  readonly resulting_revision_id: string | null;
  readonly resulting_generated_design_id: string | null;
  readonly revision_status: DesignRevisionStatus | null;
  readonly operation_type: AppearanceOperationType;
  readonly requested_value_label: string;
  readonly target_color_hex: string | null;
  readonly target_material_id: string | null;
  readonly target_texture_id: string | null;
  readonly target_finish_id: string | null;
  readonly catalogue_attribute_code: string;
  readonly status: EditRequestStatus;
  readonly stage: AppearanceEditStage;
  readonly stage_history: ReadonlyArray<string>;
  readonly technical_validation_status: "passed" | "failed" | "not_evaluated";
  readonly geometry_validation_status: ReplacementQualityOutcome;
  readonly appearance_quality_status: ReplacementQualityOutcome;
  readonly mask_semantics: "rectangular_region_only";
  readonly color_disclaimer: string | null;
  readonly limitations_note: string;
  readonly reconciliation_required: boolean;
  readonly paid_ai_triggered: boolean;
  readonly provider_intent_recorded: boolean;
  readonly reused_idempotent_result: boolean;
  readonly error_code: string | null;
  readonly error_message: string | null;
  readonly created_at: string;
  readonly completed_at: string | null;
}

export function isValidHexColor(value: string): boolean {
  return /^#[0-9A-Fa-f]{6}$/.test(value.trim());
}
