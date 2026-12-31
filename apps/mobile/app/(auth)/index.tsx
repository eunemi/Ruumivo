import { Link } from "expo-router";
import { StyleSheet, Text } from "react-native";
import { ShellScreen } from "../../src/components/shell-screen";
import { StatusBanner } from "../../src/components/status-banner";
import { RUUMIVO_COLORS, RUUMIVO_SPACING } from "../../src/theme/tokens";

export default function AuthPlaceholderScreen() {
  return (
    <ShellScreen
      eyebrow="Authentication Boundary"
      title="Sign In Coming Soon"
      subtitle="Supabase Auth and hardware-backed session storage will be implemented in the dedicated mobile authentication milestone."
    >
      <StatusBanner
        tone="warning"
        label="Not Implemented"
        message="No user account simulation or unverified login flow is enabled in this foundation milestone."
      />
      <Link href="/(tabs)" style={styles.link}>
        <Text style={styles.linkText}>Return to Home Shell</Text>
      </Link>
    </ShellScreen>
  );
}

const styles = StyleSheet.create({
  link: {
    paddingVertical: RUUMIVO_SPACING.sm,
  },
  linkText: {
    color: RUUMIVO_COLORS.primary,
    fontSize: 15,
    fontWeight: "600",
  },
});
