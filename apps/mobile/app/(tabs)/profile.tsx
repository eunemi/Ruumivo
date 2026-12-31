import { router } from "expo-router";
import { View } from "react-native";
import { ShellScreen } from "../../src/components/shell-screen";
import {
  AppText,
  InlineAlert,
  OutlineButton,
  PrimaryButton,
  TextButton,
} from "../../src/components/ui";
import { useAuth } from "../../src/providers/mobile-auth-provider";
import { useTheme } from "../../src/theme";

export default function ProfileShellScreen() {
  const { theme } = useTheme();
  const { status, user, signOut } = useAuth();

  return (
    <ShellScreen
      eyebrow="Profile"
      title="Account & Preferences"
      subtitle="Connected to Ruumivo's shared Supabase authentication and hardware-backed SecureStore session persistence."
    >
      {status === "authenticated" && user ? (
        <View style={{ gap: theme.spacing.md }}>
          <InlineAlert
            tone="success"
            title="Signed In"
            message={`Authenticated as ${user.email ?? "Ruumivo user"}.`}
          />
          <OutlineButton
            label="Sign Out"
            fullWidth
            onPress={() => {
              void signOut().then(() => router.replace("/(auth)/welcome"));
            }}
          />
        </View>
      ) : (
        <View style={{ gap: theme.spacing.md }}>
          <InlineAlert
            tone={status === "unavailable" ? "warning" : "info"}
            title={status === "unavailable" ? "Auth Unconfigured" : "Signed Out"}
            message={
              status === "unavailable"
                ? "Add EXPO_PUBLIC_SUPABASE_URL and EXPO_PUBLIC_SUPABASE_PUBLISHABLE_KEY in apps/mobile/.env.local to connect live authentication."
                : "Sign in or create an account to access your private Ruumivo workspace."
            }
          />
          <PrimaryButton
            label="Sign In"
            fullWidth
            onPress={() => router.push("/(auth)/login")}
          />
          <OutlineButton
            label="Create Account"
            fullWidth
            onPress={() => router.push("/(auth)/signup")}
          />
          <TextButton
            label="Replay Onboarding"
            fullWidth
            onPress={() => router.push("/onboarding")}
          />
          <AppText variant="caption" color="mutedForeground">
            Zero tokens are stored in unencrypted AsyncStorage.
          </AppText>
        </View>
      )}
    </ShellScreen>
  );
}
