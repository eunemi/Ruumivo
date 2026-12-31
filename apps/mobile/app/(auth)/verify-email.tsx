import { router } from "expo-router";
import { useState } from "react";
import { View } from "react-native";
import {
  AppHeader,
  AppScreen,
  AppText,
  InlineAlert,
  OutlineButton,
  PrimaryButton,
  TextInputField,
} from "../../src/components/ui";
import { validateEmail } from "../../src/lib/auth/validation";
import { useAuth } from "../../src/providers/mobile-auth-provider";
import { useTheme } from "../../src/theme";

export default function VerifyEmailScreen() {
  const { theme } = useTheme();
  const { pendingEmail, resendVerification } = useAuth();
  const [email, setEmail] = useState(pendingEmail ?? "");
  const [sending, setSending] = useState(false);
  const [notice, setNotice] = useState<{ readonly tone: "info" | "error"; readonly message: string } | null>(null);

  const handleResend = async () => {
    const err = validateEmail(email);
    if (err) {
      setNotice({ tone: "error", message: err });
      return;
    }
    setSending(true);
    try {
      const res = await resendVerification(email);
      setNotice({
        tone: res.ok ? "info" : "error",
        message: res.message ?? "Unable to resend verification email.",
      });
    } finally {
      setSending(false);
    }
  };

  return (
    <AppScreen keyboardAware scrollable>
      <AppHeader
        title="Verify Your Email"
        subtitle="Check your inbox for a confirmation link"
        onBack={() => router.back()}
      />

      <AppText variant="body" color="mutedForeground">
        If this email address is eligible, Supabase sent a verification link that
        opens back in Ruumivo via `ruumivo://auth/callback`.
      </AppText>

      {notice ? (
        <InlineAlert
          tone={notice.tone}
          title={notice.tone === "error" ? "Action Needed" : "Instructions Sent"}
          message={notice.message}
        />
      ) : null}

      <TextInputField
        label="Email address"
        keyboardType="email-address"
        autoCapitalize="none"
        value={email}
        onChangeText={setEmail}
      />

      <View style={{ gap: theme.spacing.sm }}>
        <PrimaryButton
          label="Resend Verification Email"
          fullWidth
          loading={sending}
          onPress={() => void handleResend()}
        />
        <OutlineButton
          label="Back to Sign In"
          fullWidth
          onPress={() => router.replace("/(auth)/login")}
        />
      </View>
    </AppScreen>
  );
}
