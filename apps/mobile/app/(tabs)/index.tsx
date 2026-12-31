import { StyleSheet, Text, View } from "react-native";
import { ConfigErrorState } from "../../src/components/config-error-state";
import { ShellScreen } from "../../src/components/shell-screen";
import { StatusBanner } from "../../src/components/status-banner";
import { ConnectivityCard } from "../../src/features/connectivity/connectivity-card";
import { useMobileConfig } from "../../src/hooks/use-mobile-config";
import { RUUMIVO_COLORS, RUUMIVO_RADIUS, RUUMIVO_SPACING } from "../../src/theme/tokens";

export default function HomeScreen() {
  const { config } = useMobileConfig();

  return (
    <ShellScreen
      eyebrow="Ruumivo Mobile · v0.1.0 Foundation"
      title="Studio Foundation Ready"
      subtitle="An isolated Expo + React Native + TypeScript strict foundation sharing Ruumivo's FastAPI and Supabase backend boundaries."
    >
      <ConfigErrorState errors={config.errors} />

      <StatusBanner
        tone="neutral"
        label="Foundation Milestone"
        message="Authentication, room uploads, AI redesign, furniture shopping, and push notifications are not enabled in this milestone. Device permissions are intentionally empty."
      />

      <ConnectivityCard />

      <View style={styles.metaCard}>
        <Text style={styles.metaTitle}>Planned Mobile Navigation Groups</Text>
        <Text style={styles.metaItem}>• Projects &amp; Room Workspaces</Text>
        <Text style={styles.metaItem}>• AI Room Designer &amp; Customization</Text>
        <Text style={styles.metaItem}>• Furniture Catalogue &amp; Price Comparison</Text>
        <Text style={styles.metaItem}>• Saved Designs, Wishlist &amp; Shopping Lists</Text>
        <Text style={styles.metaItem}>• Account Profile &amp; Security Settings</Text>
      </View>
    </ShellScreen>
  );
}

const styles = StyleSheet.create({
  metaCard: {
    backgroundColor: RUUMIVO_COLORS.surface,
    borderWidth: 1,
    borderColor: RUUMIVO_COLORS.border,
    borderRadius: RUUMIVO_RADIUS.lg,
    padding: RUUMIVO_SPACING.lg,
    gap: RUUMIVO_SPACING.xs,
  },
  metaTitle: {
    color: RUUMIVO_COLORS.foreground,
    fontSize: 15,
    fontWeight: "600",
    marginBottom: RUUMIVO_SPACING.xs,
  },
  metaItem: {
    color: RUUMIVO_COLORS.mutedForeground,
    fontSize: 13,
    lineHeight: 20,
  },
});
