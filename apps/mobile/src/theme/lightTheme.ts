import type { SemanticColorTokens } from "./colors";
import { RAW_BRAND_PALETTE } from "./colors";
import { MOTION_DURATION } from "./motion";
import { RADIUS } from "./radius";
import { SHADOWS } from "./shadows";
import { ICON_SIZES, LAYOUT, SPACING, TOUCH_TARGETS } from "./spacing";
import { TYPOGRAPHY_SCALE } from "./typography";

export interface AppTheme {
  readonly mode: "light" | "dark";
  readonly colors: SemanticColorTokens;
  readonly typography: typeof TYPOGRAPHY_SCALE;
  readonly spacing: typeof SPACING;
  readonly radius: typeof RADIUS;
  readonly shadows: typeof SHADOWS;
  readonly motion: typeof MOTION_DURATION;
  readonly icons: typeof ICON_SIZES;
  readonly touchTargets: typeof TOUCH_TARGETS;
  readonly layout: typeof LAYOUT;
}

export const LIGHT_COLORS: SemanticColorTokens = {
  background: RAW_BRAND_PALETTE.ivory,
  backgroundSecondary: RAW_BRAND_PALETTE.softBeige,
  surface: RAW_BRAND_PALETTE.white,
  surfaceElevated: RAW_BRAND_PALETTE.white,
  foreground: RAW_BRAND_PALETTE.charcoal,
  muted: "#E6E0D5",
  // Uses #5D5F59 instead of raw #74766F to preserve >= 5.3:1 AA contrast on beige/ivory.
  mutedForeground: RAW_BRAND_PALETTE.accessibleMuted,
  primary: RAW_BRAND_PALETTE.deepOlive,
  primaryPressed: "#364233",
  primaryForeground: "#FFFFFF",
  secondary: RAW_BRAND_PALETTE.softBeige,
  secondaryPressed: "#DFD7C8",
  secondaryForeground: RAW_BRAND_PALETTE.charcoal,
  accent: RAW_BRAND_PALETTE.terracotta,
  accentPressed: "#B57B60",
  accentForeground: RAW_BRAND_PALETTE.charcoal,
  border: RAW_BRAND_PALETTE.hairlineBorder,
  borderStrong: RAW_BRAND_PALETTE.strongBorder,
  divider: "#E6E1D7",
  focus: RAW_BRAND_PALETTE.deepOlive,
  disabledBackground: "#E6E1D7",
  disabledForeground: "#5A5C56",
  overlay: "rgba(34, 37, 33, 0.52)",
  success: "#2F5238",
  successSurface: "#EBF2EC",
  successBorder: "#B8CEBC",
  warning: "#7A4E12",
  warningSurface: "#FAF0DF",
  warningBorder: "#E2C89C",
  error: "#8E2F23",
  errorSurface: "#FCECE9",
  errorBorder: "#E5B4AC",
  info: "#264B63",
  infoSurface: "#EBF2F6",
  infoBorder: "#B5C9D6",
};

export const lightTheme: AppTheme = {
  mode: "light",
  colors: LIGHT_COLORS,
  typography: TYPOGRAPHY_SCALE,
  spacing: SPACING,
  radius: RADIUS,
  shadows: SHADOWS,
  motion: MOTION_DURATION,
  icons: ICON_SIZES,
  touchTargets: TOUCH_TARGETS,
  layout: LAYOUT,
};
