import { StyleSheet, Text, View } from "react-native";
import { RUUMIVO_COLORS, RUUMIVO_RADIUS, RUUMIVO_SPACING } from "../theme/tokens";

export type StatusTone = "neutral" | "success" | "warning" | "error";

export interface StatusBannerProps {
  readonly tone: StatusTone;
  readonly label: string;
  readonly message: string;
}

const TONE_MAP: Record<
  StatusTone,
  { readonly bg: string; readonly border: string; readonly fg: string }
> = {
  neutral: {
    bg: RUUMIVO_COLORS.backgroundSecondary,
    border: RUUMIVO_COLORS.border,
    fg: RUUMIVO_COLORS.foreground,
  },
  success: {
    bg: RUUMIVO_COLORS.successSurface,
    border: RUUMIVO_COLORS.successBorder,
    fg: RUUMIVO_COLORS.success,
  },
  warning: {
    bg: RUUMIVO_COLORS.warningSurface,
    border: RUUMIVO_COLORS.warningBorder,
    fg: RUUMIVO_COLORS.warning,
  },
  error: {
    bg: RUUMIVO_COLORS.errorSurface,
    border: RUUMIVO_COLORS.errorBorder,
    fg: RUUMIVO_COLORS.error,
  },
};

/**
 * Accessible status notice pairing color with explicit text labels.
 */
export function StatusBanner({ tone, label, message }: StatusBannerProps) {
  const palette = TONE_MAP[tone];
  return (
    <View
      accessibilityRole={tone === "error" ? "alert" : "text"}
      style={[
        styles.banner,
        { backgroundColor: palette.bg, borderColor: palette.border },
      ]}
    >
      <Text style={[styles.label, { color: palette.fg }]}>{label}</Text>
      <Text style={styles.message}>{message}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  banner: {
    borderWidth: 1,
    borderRadius: RUUMIVO_RADIUS.md,
    padding: RUUMIVO_SPACING.md,
    gap: RUUMIVO_SPACING.xs,
  },
  label: {
    fontSize: 12,
    fontWeight: "700",
    letterSpacing: 0.4,
    textTransform: "uppercase",
  },
  message: {
    color: RUUMIVO_COLORS.foreground,
    fontSize: 13,
    lineHeight: 19,
  },
});
