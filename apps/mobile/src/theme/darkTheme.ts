import type { SemanticColorTokens } from "./colors";
import type { AppTheme } from "./lightTheme";
import { MOTION_DURATION } from "./motion";
import { RADIUS } from "./radius";
import { SHADOWS } from "./shadows";
import { ICON_SIZES, LAYOUT, SPACING, TOUCH_TARGETS } from "./spacing";
import { TYPOGRAPHY_SCALE } from "./typography";

/**
 * Calibrated dark semantic token structure (preview-ready only).
 * Light mode remains the default; user dark-mode toggle stays hidden until all
 * production screens pass visual & contrast verification on real devices.
 */
export const DARK_COLORS: SemanticColorTokens = {
  background: "#171A16",
  backgroundSecondary: "#20241F",
  surface: "#252924",
  surfaceElevated: "#2D322C",
  foreground: "#F3F1EA",
  muted: "#30352F",
  mutedForeground: "#C2C3BA",
  primary: "#8FA889",
  primaryPressed: "#7C9676",
  primaryForeground: "#171A16",
  secondary: "#30352F",
  secondaryPressed: "#3B4139",
  secondaryForeground: "#F3F1EA",
  accent: "#D9A48B",
  accentPressed: "#C9937A",
  accentForeground: "#171A16",
  border: "#3A4038",
  borderStrong: "#8F948B",
  divider: "#343933",
  focus: "#A6BE9F",
  disabledBackground: "#2A2E29",
  disabledForeground: "#9DA097",
  overlay: "rgba(0, 0, 0, 0.68)",
  success: "#A3CFA9",
  successSurface: "#1E2D21",
  successBorder: "#3F5E45",
  warning: "#ECC789",
  warningSurface: "#2E2516",
  warningBorder: "#64502A",
  error: "#F2A99E",
  errorSurface: "#321D1A",
  errorBorder: "#6B3831",
  info: "#A2CBE6",
  infoSurface: "#1B2933",
  infoBorder: "#39576B",
};

export const darkTheme: AppTheme = {
  mode: "dark",
  colors: DARK_COLORS,
  typography: TYPOGRAPHY_SCALE,
  spacing: SPACING,
  radius: RADIUS,
  shadows: SHADOWS,
  motion: MOTION_DURATION,
  icons: ICON_SIZES,
  touchTargets: TOUCH_TARGETS,
  layout: LAYOUT,
};
