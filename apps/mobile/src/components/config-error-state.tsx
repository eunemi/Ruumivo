import { StyleSheet, Text, View } from "react-native";
import { RUUMIVO_COLORS, RUUMIVO_RADIUS, RUUMIVO_SPACING } from "../theme/tokens";

export interface ConfigErrorStateProps {
  readonly errors: ReadonlyArray<string>;
}

export function ConfigErrorState({ errors }: ConfigErrorStateProps) {
  if (errors.length === 0) {
    return null;
  }

  return (
    <View accessibilityRole="alert" style={styles.card}>
      <Text style={styles.title}>Configuration Issues Detected</Text>
      {errors.map((err) => (
        <Text key={err} style={styles.item}>
          • {err}
        </Text>
      ))}
    </View>
  );
}

const styles = StyleSheet.create({
  card: {
    backgroundColor: RUUMIVO_COLORS.errorSurface,
    borderWidth: 1,
    borderColor: RUUMIVO_COLORS.errorBorder,
    borderRadius: RUUMIVO_RADIUS.md,
    padding: RUUMIVO_SPACING.lg,
    gap: RUUMIVO_SPACING.xs,
  },
  title: {
    color: RUUMIVO_COLORS.error,
    fontSize: 14,
    fontWeight: "700",
    marginBottom: RUUMIVO_SPACING.xs,
  },
  item: {
    color: RUUMIVO_COLORS.foreground,
    fontSize: 13,
    lineHeight: 19,
  },
});
