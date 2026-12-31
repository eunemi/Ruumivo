import { router } from "expo-router";
import { View } from "react-native";
import {
  AppHeading,
  AppScreen,
  AppText,
  InlineAlert,
  OutlineButton,
  PrimaryButton,
} from "../../src/components/ui";
import { useTheme } from "../../src/theme";

export default function SessionExpiredScreen() {
  const { theme } = useTheme();
  return (
    <AppScreen scrollable>
      <View style={{ gap: theme.spacing.md, paddingTop: theme.spacing.xl }}>
        <AppHeading level={1}>Your Session Expired</AppHeading>
        <AppText variant="body" color="mutedForeground">
          For your security, your session has ended. Sign in again to continue
          accessing your private room designs, budgets, and shopping lists.
        </AppText>
      </View>

      <InlineAlert
        tone="warning"
        title="Signed Out Safely"
        message="Unfinished changes were not resubmitted automatically. No paid AI request was replayed."
      />

      <View style={{ gap: theme.spacing.sm }}>
        <PrimaryButton
          label="Sign In Again"
          fullWidth
          onPress={() => router.replace("/(auth)/login")}
        />
        <OutlineButton
          label="Return to Welcome"
          fullWidth
          onPress={() => router.replace("/(auth)/welcome")}
        />
      </View>
    </AppScreen>
  );
}
