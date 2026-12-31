import { Link } from "expo-router";
import { StyleSheet, Text } from "react-native";
import { ShellScreen } from "../../src/components/shell-screen";
import { StatusBanner } from "../../src/components/status-banner";
import { RUUMIVO_COLORS, RUUMIVO_SPACING } from "../../src/theme/tokens";

export default function ProfileShellScreen() {
  return (
    <ShellScreen
      eyebrow="Profile"
      title="Account & Preferences"
      subtitle="Secure Supabase Auth sign-in, hardware-backed token storage, and account settings will land in the mobile auth milestone."
    >
      <StatusBanner
        tone="warning"
        label="Signed Out"
        message="No user profile or authenticated session is simulated in this foundation."
      />
      <Link href="/(auth)" style={styles.link}>
        <Text style={styles.linkText}>Preview Auth Boundary Screen</Text>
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
