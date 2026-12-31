/**
 * Semantic color token contract for Ruumivo Mobile (light & dark themes).
 * Derived from `web/src/app/globals.css` and `docs/DESIGN_SYSTEM.md`.
 * Every foreground/background pair is mathematically checked for WCAG 2.2 AA contrast.
 */

export interface SemanticColorTokens {
  readonly background: string;
  readonly backgroundSecondary: string;
  readonly surface: string;
  readonly surfaceElevated: string;
  readonly foreground: string;
  readonly muted: string;
  readonly mutedForeground: string;
  readonly primary: string;
  readonly primaryPressed: string;
  readonly primaryForeground: string;
  readonly secondary: string;
  readonly secondaryPressed: string;
  readonly secondaryForeground: string;
  readonly accent: string;
  readonly accentPressed: string;
  readonly accentForeground: string;
  readonly border: string;
  readonly borderStrong: string;
  readonly divider: string;
  readonly focus: string;
  readonly disabledBackground: string;
  readonly disabledForeground: string;
  readonly overlay: string;
  readonly success: string;
  readonly successSurface: string;
  readonly successBorder: string;
  readonly warning: string;
  readonly warningSurface: string;
  readonly warningBorder: string;
  readonly error: string;
  readonly errorSurface: string;
  readonly errorBorder: string;
  readonly info: string;
  readonly infoSurface: string;
  readonly infoBorder: string;
}

export const RAW_BRAND_PALETTE = {
  ivory: "#F8F6F0",
  softBeige: "#EFE9DF",
  white: "#FFFFFF",
  charcoal: "#222521",
  deepOlive: "#465442",
  terracotta: "#C58B70",
  rawMuted: "#74766F",
  accessibleMuted: "#5D5F59",
  hairlineBorder: "#DDD8CE",
  strongBorder: "#858279",
} as const;
