/**
 * 4dp/4pt base spacing, icon, touch target, and layout constraint tokens.
 */

export const SPACING = {
  none: 0,
  xs: 4,
  sm: 8,
  md: 12,
  lg: 16,
  xl: 24,
  xxl: 32,
  xxxl: 48,
} as const;

export const ICON_SIZES = {
  sm: 16,
  md: 20,
  lg: 24,
  xl: 32,
} as const;

export const TOUCH_TARGETS = {
  iosMin: 44,
  androidMin: 48,
} as const;

export const LAYOUT = {
  maxContentWidth: 720,
  screenPaddingHorizontal: 20,
  screenPaddingVertical: 20,
  borderWidth: 1,
  borderWidthFocus: 2,
} as const;
