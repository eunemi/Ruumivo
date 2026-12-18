import type {
  ColorPalettePreference,
  DesignerCurrency,
  RedesignIntensity,
  RoomType,
  StyleCategory,
  VariationMode,
} from "@/types/designer";

export const ROOM_IMAGE_MAX_BYTES = 15 * 1024 * 1024; // 15 MiB (matches FastAPI ROOM_IMAGE_MAX_BYTES)
export const ROOM_IMAGE_MIN_DIMENSION = 256;
export const ROOM_IMAGE_MAX_DIMENSION = 8192;
export const ROOM_IMAGE_ACCEPT_ATTR = "image/jpeg,image/png,image/webp";
export const ALLOWED_ROOM_IMAGE_MIMES: ReadonlyArray<string> = [
  "image/jpeg",
  "image/png",
  "image/webp",
];

export const ROOM_DESIGN_NOTES_MAX_LENGTH = 2000;
export const MAX_PRESERVE_REPLACE_ITEMS = 10;
export const MAX_SHORT_TEXT_LENGTH = 120;
export const MAX_BUDGET_AMOUNT = 9_999_999_999.99;
export const DEFAULT_CONSENT_POLICY_VERSION = "dpdp-v1";
export const FIXED_OUTPUT_COUNT = 1;
export const MAX_VARIATIONS_PER_GROUP = 4;

export const VARIATION_MODE_OPTIONS: ReadonlyArray<{
  readonly value: VariationMode;
  readonly label: string;
  readonly description: string;
}> = [
  {
    value: "single",
    label: "Single Design",
    description: "One focused interior concept using your selected style.",
  },
  {
    value: "same_style",
    label: "Same-Style Variations",
    description:
      "Up to 4 distinct interpretations of furniture, textures, lighting, and accents within one style.",
  },
  {
    value: "different_styles",
    label: "Different-Style Variations",
    description:
      "Compare 2 to 4 approved interior styles generated from the same source photograph.",
  },
];

export const VARIATION_COUNT_OPTIONS: ReadonlyArray<number> = [1, 2, 3, 4];

export const POLL_INITIAL_MS = 2000;
export const POLL_BACKOFF_STEPS_MS: ReadonlyArray<number> = [
  2000, 4000, 8000, 15000,
];
export const POLL_HIDDEN_INTERVAL_MS = 30000;
export const RETRY_AFTER_MIN_MS = 1000;
export const RETRY_AFTER_MAX_MS = 60000;

export interface RoomTypeOption {
  readonly value: RoomType;
  readonly label: string;
}

export const ROOM_TYPE_OPTIONS: ReadonlyArray<RoomTypeOption> = [
  { value: "living_room", label: "Living Room" },
  { value: "bedroom", label: "Bedroom" },
  { value: "kitchen", label: "Kitchen" },
  { value: "dining_room", label: "Dining Room" },
  { value: "home_office", label: "Home Office" },
  { value: "bathroom", label: "Bathroom" },
  { value: "balcony", label: "Balcony" },
  { value: "other", label: "Other" },
];

export function getRoomTypeLabel(roomType: RoomType): string {
  return (
    ROOM_TYPE_OPTIONS.find((option) => option.value === roomType)?.label ??
    "Room"
  );
}

export interface DesignerCurrencyOption {
  readonly code: DesignerCurrency;
  readonly label: string;
}

export const DESIGNER_CURRENCY_OPTIONS: ReadonlyArray<DesignerCurrencyOption> =
  [
    { code: "INR", label: "INR — Indian Rupee" },
    { code: "USD", label: "USD — US Dollar" },
    { code: "EUR", label: "EUR — Euro" },
    { code: "GBP", label: "GBP — British Pound" },
    { code: "AED", label: "AED — UAE Dirham" },
    { code: "SGD", label: "SGD — Singapore Dollar" },
  ];

export const DESIGNER_CURRENCY_CODES: ReadonlySet<string> = new Set(
  DESIGNER_CURRENCY_OPTIONS.map((option) => option.code),
);

export const STYLE_CATEGORY_FILTERS: ReadonlyArray<{
  readonly value: "all" | StyleCategory;
  readonly label: string;
}> = [
  { value: "all", label: "All Styles" },
  { value: "Indian", label: "Indian" },
  { value: "International", label: "International" },
  { value: "Aesthetic", label: "Aesthetic" },
];

/**
 * Approved local static style preview images already present in `web/public/images/styles/`.
 * Never fabricates URLs for styles without a verified local image asset.
 */
export const VERIFIED_LOCAL_STYLE_PREVIEWS: Readonly<Record<string, string>> = {
  "modern-indian": "/images/styles/modern-indian.jpg",
  scandinavian: "/images/styles/scandinavian.jpg",
  japandi: "/images/styles/japandi.jpg",
  bohemian: "/images/styles/bohemian.jpg",
  contemporary: "/images/styles/contemporary.jpg",
  "traditional-indian": "/images/styles/traditional-indian.jpg",
};

export interface RedesignIntensityOption {
  readonly value: RedesignIntensity;
  readonly label: string;
  readonly description: string;
}

export const REDESIGN_INTENSITY_OPTIONS: ReadonlyArray<RedesignIntensityOption> =
  [
    {
      value: "light_refresh",
      label: "Light Refresh",
      description:
        "Cosmetic finish, textile, and decor updates while retaining most existing furniture.",
    },
    {
      value: "balanced_makeover",
      label: "Balanced Makeover",
      description:
        "Selective movable furniture updates paired with coordinated materials, lighting, and decor.",
    },
    {
      value: "complete_restyle",
      label: "Complete Restyle",
      description:
        "Extensive cosmetic and movable furniture transformation while preserving existing architecture.",
    },
  ];

export interface CuratedColorPalettePreset {
  readonly id: string;
  readonly name: string;
  readonly description: string;
  readonly swatches: ReadonlyArray<{
    readonly hex: string;
    readonly label: string;
  }>;
  readonly preference: ColorPalettePreference;
}

/**
 * Optional client-side palette presets mapped strictly to backend ColorPalettePreference HEX tokens.
 * Selecting a preset simply fills the validated color_palette request payload; never guarantees paint matches.
 */
export const CURATED_COLOR_PALETTES: ReadonlyArray<CuratedColorPalettePreset> =
  [
    {
      id: "warm-neutrals",
      name: "Warm Neutrals",
      description: "Ivory, oat, and stone undertones.",
      swatches: [
        { hex: "#F5F1E8", label: "Warm Ivory" },
        { hex: "#DDD3C4", label: "Soft Oat" },
        { hex: "#B7A690", label: "Taupe Stone" },
        { hex: "#4A433B", label: "Deep Umber" },
      ],
      preference: {
        primary_color: "#F5F1E8",
        secondary_colors: ["#DDD3C4"],
        accent_colors: ["#4A433B"],
        neutral_colors: ["#B7A690"],
      },
    },
    {
      id: "earthy-tones",
      name: "Earthy Tones",
      description: "Sandstone, clay, and raw olive.",
      swatches: [
        { hex: "#EFE7D9", label: "Sand Linen" },
        { hex: "#A8876A", label: "Warm Clay" },
        { hex: "#5C6850", label: "Olive Moss" },
        { hex: "#3D352E", label: "Espresso" },
      ],
      preference: {
        primary_color: "#EFE7D9",
        secondary_colors: ["#A8876A"],
        accent_colors: ["#5C6850"],
        neutral_colors: ["#3D352E"],
      },
    },
    {
      id: "sage-green",
      name: "Sage Green",
      description: "Calm botanical greens with linen.",
      swatches: [
        { hex: "#F3F2EC", label: "Chalk White" },
        { hex: "#8FA18C", label: "Muted Sage" },
        { hex: "#465442", label: "Deep Olive" },
        { hex: "#CBBCA8", label: "Warm Flax" },
      ],
      preference: {
        primary_color: "#8FA18C",
        secondary_colors: ["#F3F2EC", "#CBBCA8"],
        accent_colors: ["#465442"],
      },
    },
    {
      id: "ivory-and-gold",
      name: "Ivory & Gold",
      description: "Soft ivory paired with muted brass.",
      swatches: [
        { hex: "#FAF7F0", label: "Alabaster" },
        { hex: "#E5DAC6", label: "Champagne Linen" },
        { hex: "#B9975B", label: "Brushed Brass" },
        { hex: "#33312C", label: "Charcoal" },
      ],
      preference: {
        primary_color: "#FAF7F0",
        secondary_colors: ["#E5DAC6"],
        accent_colors: ["#B9975B"],
        neutral_colors: ["#33312C"],
      },
    },
    {
      id: "cool-neutrals",
      name: "Cool Neutrals",
      description: "Mist gray, slate, and crisp plaster.",
      swatches: [
        { hex: "#F1F3F2", label: "Mist Plaster" },
        { hex: "#C8CDD0", label: "Pebble Gray" },
        { hex: "#6B7478", label: "Muted Slate" },
        { hex: "#2E3436", label: "Graphite" },
      ],
      preference: {
        primary_color: "#F1F3F2",
        secondary_colors: ["#C8CDD0"],
        accent_colors: ["#6B7478"],
        neutral_colors: ["#2E3436"],
      },
    },
    {
      id: "terracotta",
      name: "Terracotta",
      description: "Sun-baked clay balanced by plaster.",
      swatches: [
        { hex: "#F6EFE7", label: "Limewash" },
        { hex: "#C58B70", label: "Muted Terracotta" },
        { hex: "#9E5E45", label: "Baked Clay" },
        { hex: "#4D4A42", label: "Warm Slate" },
      ],
      preference: {
        primary_color: "#C58B70",
        secondary_colors: ["#F6EFE7"],
        accent_colors: ["#9E5E45"],
        neutral_colors: ["#4D4A42"],
      },
    },
    {
      id: "monochrome",
      name: "Monochrome",
      description: "Tailored tonal grays and charcoal.",
      swatches: [
        { hex: "#F4F4F2", label: "Off White" },
        { hex: "#C7C7C2", label: "Light Ash" },
        { hex: "#6E6F6B", label: "Mid Charcoal" },
        { hex: "#222521", label: "Deep Ink" },
      ],
      preference: {
        primary_color: "#F4F4F2",
        secondary_colors: ["#C7C7C2"],
        accent_colors: ["#222521"],
        neutral_colors: ["#6E6F6B"],
      },
    },
    {
      id: "natural-wood",
      name: "Natural Wood",
      description: "Oak, teak warmth, and woven neutrals.",
      swatches: [
        { hex: "#F4EEE3", label: "Raw Linen" },
        { hex: "#C49A6C", label: "Honey Oak" },
        { hex: "#8B6342", label: "Warm Teak" },
        { hex: "#4D3B2C", label: "Walnut" },
      ],
      preference: {
        primary_color: "#C49A6C",
        secondary_colors: ["#F4EEE3"],
        accent_colors: ["#8B6342"],
        neutral_colors: ["#4D3B2C"],
      },
    },
  ];
