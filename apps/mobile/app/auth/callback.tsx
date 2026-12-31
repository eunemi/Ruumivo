import { router, useLocalSearchParams } from "expo-router";
import { useEffect, useState } from "react";
import { Linking, View } from "react-native";
import {
  AppHeader,
  AppScreen,
  InlineAlert,
  LoadingSpinner,
  PrimaryButton,
} from "../../src/components/ui";
import { useAuth } from "../../src/providers/mobile-auth-provider";
import { useTheme } from "../../src/theme";

/**
 * Handles PKCE deep-link callbacks (`ruumivo://auth/callback?code=...&type=...`).
 * Never renders or logs raw auth codes or tokens.
 */
export default function AuthCallbackScreen() {
  const { theme } = useTheme();
  const { handleCallbackUrl } = useAuth();
  const params = useLocalSearchParams<{ url?: string }>();
  const [state, setState] = useState<{
    readonly kind: "processing" | "error";
    readonly message?: string;
  }>({ kind: "processing" });

  useEffect(() => {
    let active = true;
    const run = async () => {
      const candidate =
        typeof params.url === "string" && params.url.length > 0
          ? params.url
          : await Linking.getInitialURL();
      if (!active) return;
      if (!candidate) {
        setState({
          kind: "error",
          message: "No authentication callback link was provided.",
        });
        return;
      }
      const res = await handleCallbackUrl(candidate);
      if (!active) return;
      if (res.ok && res.status === "recovery") {
        router.replace("/(auth)/reset-password");
        return;
      }
      if (res.ok) {
        router.replace("/(tabs)");
        return;
      }
      setState({
        kind: "error",
        message: res.message ?? "Unable to complete authentication link verification.",
      });
    };
    void run();
    return () => {
      active = false;
    };
  }, [handleCallbackUrl, params.url]);

  return (
    <AppScreen scrollable>
      <AppHeader title="Verifying Link" subtitle="Ruumivo secure authentication callback" />
      {state.kind === "processing" ? (
        <View style={{ paddingVertical: theme.spacing.xl }}>
          <LoadingSpinner label="Completing secure verification..." />
        </View>
      ) : (
        <View style={{ gap: theme.spacing.md }}>
          <InlineAlert
            tone="error"
            title="Verification Failed"
            message={state.message ?? "This link is invalid or expired."}
          />
          <PrimaryButton
            label="Go to Sign In"
            fullWidth
            onPress={() => router.replace("/(auth)/login")}
          />
        </View>
      )}
    </AppScreen>
  );
}
