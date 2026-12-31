import { router } from "expo-router";
import { View } from "react-native";
import {
  AppHeading,
  AppScreen,
  AppText,
  InlineAlert,
  OutlineButton,
  PrimaryButton,
  StatusBadge,
  TextButton,
} from "../../src/components/ui";
import { useAuth } from "../../src/providers/mobile-auth-provider";
import { useTheme } from "../../src/theme";

export default function WelcomeScreen() {
  const { theme } = useTheme();
  const { status } = useAuth();

  return (
    <AppScreen scrollable>
      <View style={{ gap: theme.spacing.md, paddingTop: theme.spacing.xl }}>
        <StatusBadge label="Ruumivo Mobile" tone="neutral" />
        <AppHeading level={1}>Reimagine your space. Redefine your home.</AppHeading>
        <AppText variant="bodyLg" color="mutedForeground">
          Sign in with your existing Ruumivo account to access rooms, saved
          designs, budgets, wishlists, and shopping lists.
        </AppText>
      </View>

      {status === "unavailable" ? (
        <InlineAlert
          tone="warning"
          title="Authentication Service Unconfigured"
          message="Add EXPO_PUBLIC_SUPABASE_URL and EXPO_PUBLIC_SUPABASE_PUBLISHABLE_KEY in apps/mobile/.env.local to enable live sign-in."
        />
      ) : null}

      <View style={{ gap: theme.spacing.sm }}>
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
          label="Preview App Shell"
          fullWidth
          onPress={() => router.replace("/(tabs)")}
        />
      </View>
    </AppScreen>
  );
}
