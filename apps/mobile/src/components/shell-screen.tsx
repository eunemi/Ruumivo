import type { ReactNode } from "react";
import { ScrollView, StyleSheet, Text, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { RUUMIVO_COLORS, RUUMIVO_SPACING } from "../theme/tokens";

export interface ShellScreenProps {
  readonly eyebrow: string;
  readonly title: string;
  readonly subtitle: string;
  readonly children?: ReactNode;
}

/**
 * Shared safe-area editorial screen container matching Ruumivo's ivory canvas aesthetic.
 */
export function ShellScreen({
  eyebrow,
  title,
  subtitle,
  children,
}: ShellScreenProps) {
  return (
    <SafeAreaView style={styles.safeArea} edges={["top", "left", "right"]}>
      <ScrollView contentContainerStyle={styles.scrollContent}>
        <View style={styles.header}>
          <Text style={styles.eyebrow}>{eyebrow}</Text>
          <Text accessibilityRole="header" style={styles.title}>
            {title}
          </Text>
          <Text style={styles.subtitle}>{subtitle}</Text>
        </View>
        <View style={styles.body}>{children}</View>
      </ScrollView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safeArea: {
    flex: 1,
    backgroundColor: RUUMIVO_COLORS.background,
  },
  scrollContent: {
    padding: RUUMIVO_SPACING.xl,
    gap: RUUMIVO_SPACING.xl,
  },
  header: {
    gap: RUUMIVO_SPACING.sm,
    borderBottomWidth: 1,
    borderBottomColor: RUUMIVO_COLORS.border,
    paddingBottom: RUUMIVO_SPACING.lg,
  },
  eyebrow: {
    color: RUUMIVO_COLORS.primary,
    fontSize: 11,
    fontWeight: "700",
    letterSpacing: 1.4,
    textTransform: "uppercase",
  },
  title: {
    color: RUUMIVO_COLORS.foreground,
    fontSize: 28,
    fontWeight: "600",
  },
  subtitle: {
    color: RUUMIVO_COLORS.mutedForeground,
    fontSize: 15,
    lineHeight: 22,
  },
  body: {
    gap: RUUMIVO_SPACING.lg,
  },
});
