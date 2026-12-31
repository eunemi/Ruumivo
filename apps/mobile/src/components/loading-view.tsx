import { ActivityIndicator, StyleSheet, Text, View } from "react-native";
import { RUUMIVO_COLORS, RUUMIVO_SPACING } from "../theme/tokens";

export interface LoadingViewProps {
  readonly message?: string;
}

export function LoadingView({ message = "Loading Ruumivo..." }: LoadingViewProps) {
  return (
    <View style={styles.container} accessibilityLabel={message}>
      <ActivityIndicator size="small" color={RUUMIVO_COLORS.primary} />
      <Text style={styles.text}>{message}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    alignItems: "center",
    justifyContent: "center",
    backgroundColor: RUUMIVO_COLORS.background,
    gap: RUUMIVO_SPACING.md,
    padding: RUUMIVO_SPACING.xl,
  },
  text: {
    color: RUUMIVO_COLORS.mutedForeground,
    fontSize: 14,
  },
});
