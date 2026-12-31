/**
 * Ruumivo Mobile Typography Tokens.
 * Planned brand families: Playfair Display (display/editorial) & Manrope (UI/body).
 * Until licensed TTF/OTF font files are added and loaded via `expo-font`, components
 * automatically resolve to platform serif/sans system fallbacks with accessibility scaling enabled.
 */

export const FONT_FAMILIES = {
  displayPlanned: "Playfair Display",
  bodyPlanned: "Manrope",
  serifFallbackIos: "Georgia",
  serifFallbackAndroid: "serif",
  sansFallbackIos: "System",
  sansFallbackAndroid: "sans-serif",
} as const;

export const FONT_WEIGHTS = {
  regular: "400",
  medium: "500",
  semibold: "600",
  bold: "700",
} as const;

export interface TypeScaleToken {
  readonly fontSize: number;
  readonly lineHeight: number;
  readonly fontWeight: "400" | "500" | "600" | "700";
  readonly letterSpacing: number;
  readonly family: "display" | "body";
}

export const TYPOGRAPHY_SCALE = {
  display: { fontSize: 32, lineHeight: 40, fontWeight: "600", letterSpacing: -0.4, family: "display" },
  h1: { fontSize: 28, lineHeight: 34, fontWeight: "600", letterSpacing: -0.3, family: "display" },
  h2: { fontSize: 22, lineHeight: 28, fontWeight: "600", letterSpacing: -0.2, family: "display" },
  h3: { fontSize: 18, lineHeight: 24, fontWeight: "600", letterSpacing: 0, family: "body" },
  bodyLg: { fontSize: 16, lineHeight: 24, fontWeight: "400", letterSpacing: 0, family: "body" },
  body: { fontSize: 15, lineHeight: 22, fontWeight: "400", letterSpacing: 0, family: "body" },
  bodySm: { fontSize: 13, lineHeight: 19, fontWeight: "400", letterSpacing: 0, family: "body" },
  label: { fontSize: 12, lineHeight: 16, fontWeight: "700", letterSpacing: 0.8, family: "body" },
  caption: { fontSize: 12, lineHeight: 16, fontWeight: "400", letterSpacing: 0.1, family: "body" },
  button: { fontSize: 15, lineHeight: 20, fontWeight: "600", letterSpacing: 0.1, family: "body" },
  price: { fontSize: 18, lineHeight: 24, fontWeight: "600", letterSpacing: 0, family: "body" },
} as const satisfies Record<string, TypeScaleToken>;

export type TypographyVariant = keyof typeof TYPOGRAPHY_SCALE;
