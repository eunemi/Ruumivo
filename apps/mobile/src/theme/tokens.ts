/**
 * Ruumivo Mobile Design Tokens (light-first warm editorial palette).
 * Mirrors `web/src/app/globals.css` and `docs/DESIGN_SYSTEM.md` using RN-compatible values.
 */

export const RUUMIVO_COLORS = {
  background: "#F8F6F0",
  backgroundSecondary: "#EFE9DF",
  surface: "#FFFFFF",
  foreground: "#222521",
  muted: "#E6E0D5",
  mutedForeground: "#5D5F59",
  primary: "#465442",
  primaryHover: "#3A4637",
  primaryForeground: "#FFFFFF",
  accent: "#C58B70",
  accentForeground: "#222521",
  border: "#DDD8CE",
  borderStrong: "#858279",
  success: "#2F5238",
  successSurface: "#EBF2EC",
  successBorder: "#B8CEBC",
  warning: "#7A4E12",
  warningSurface: "#FAF0DF",
  warningBorder: "#E2C89C",
  error: "#8E2F23",
  errorSurface: "#FCECE9",
  errorBorder: "#E5B4AC",
} as const;

export const RUUMIVO_SPACING = {
  xs: 4,
  sm: 8,
  md: 12,
  lg: 16,
  xl: 24,
  xxl: 32,
} as const;

export const RUUMIVO_RADIUS = {
  sm: 6,
  md: 10,
  lg: 14,
  pill: 999,
} as const;

export const RUUMIVO_TOUCH_MIN = 44;
