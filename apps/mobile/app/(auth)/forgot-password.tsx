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

export default function ForgotPasswordScreen() {
  const { theme } = useTheme();
  const { requestPasswordReset } = useAuth();
  const [email, setEmail] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [notice, setNotice] = useState<{ readonly tone: "info" | "error"; readonly message: string } | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async () => {
    const emailErr = validateEmail(email) ?? null;
    setErr(emailErr);
    setNotice(null);
    if (emailErr) return;

    setSubmitting(true);
    try {
      const res = await requestPasswordReset(email);
      setNotice({
        tone: res.ok ? "info" : "error",
        message: res.message ?? "Unable to request password reset right now.",
      });
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <AppScreen keyboardAware scrollable>
      <AppHeader
        title="Forgot Password"
        subtitle="Request a secure recovery link"
        onBack={() => router.back()}
      />

      <AppText variant="body" color="mutedForeground">
        Enter the email address associated with your Ruumivo account. For your
        privacy, we return the same confirmation whether or not an account exists.
      </AppText>

      {notice ? (
        <InlineAlert
          tone={notice.tone}
          title={notice.tone === "error" ? "Request Failed" : "Check Your Inbox"}
          message={notice.message}
        />
      ) : null}

      <TextInputField
        label="Email address"
        required
        keyboardType="email-address"
        autoCapitalize="none"
        value={email}
        onChangeText={setEmail}
        error={err}
      />

      <View style={{ gap: theme.spacing.sm }}>
        <PrimaryButton
          label="Send Reset Link"
          fullWidth
          loading={submitting}
          onPress={() => void handleSubmit()}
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
