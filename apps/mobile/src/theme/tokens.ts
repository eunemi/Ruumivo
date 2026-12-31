/**
 * Backwards-compatible token bridge for PART 15.1 shell components.
 * New components must consume semantic tokens via `useTheme()` from `src/theme`.
 */
import { LIGHT_COLORS } from "./lightTheme";
import { RADIUS } from "./radius";
import { SPACING, TOUCH_TARGETS } from "./spacing";

export const RUUMIVO_COLORS = {
  background: LIGHT_COLORS.background,
  backgroundSecondary: LIGHT_COLORS.backgroundSecondary,
  surface: LIGHT_COLORS.surface,
  foreground: LIGHT_COLORS.foreground,
  muted: LIGHT_COLORS.muted,
  mutedForeground: LIGHT_COLORS.mutedForeground,
  primary: LIGHT_COLORS.primary,
  primaryHover: LIGHT_COLORS.primaryPressed,
  primaryForeground: LIGHT_COLORS.primaryForeground,
  accent: LIGHT_COLORS.accent,
  accentForeground: LIGHT_COLORS.accentForeground,
  border: LIGHT_COLORS.border,
  borderStrong: LIGHT_COLORS.borderStrong,
  success: LIGHT_COLORS.success,
  successSurface: LIGHT_COLORS.successSurface,
  successBorder: LIGHT_COLORS.successBorder,
  warning: LIGHT_COLORS.warning,
  warningSurface: LIGHT_COLORS.warningSurface,
  warningBorder: LIGHT_COLORS.warningBorder,
  error: LIGHT_COLORS.error,
  errorSurface: LIGHT_COLORS.errorSurface,
  errorBorder: LIGHT_COLORS.errorBorder,
} as const;

export const RUUMIVO_SPACING = {
  xs: SPACING.xs,
  sm: SPACING.sm,
  md: SPACING.md,
  lg: SPACING.lg,
  xl: SPACING.xl,
  xxl: SPACING.xxl,
} as const;

export const RUUMIVO_RADIUS = {
  sm: RADIUS.sm,
  md: RADIUS.md,
  lg: RADIUS.lg,
  pill: RADIUS.pill,
} as const;

export const RUUMIVO_TOUCH_MIN = TOUCH_TARGETS.iosMin;
