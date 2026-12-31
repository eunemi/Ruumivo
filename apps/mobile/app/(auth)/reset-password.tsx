import { router } from "expo-router";
import { useState } from "react";
import { View } from "react-native";
import {
  AppHeader,
  AppScreen,
  InlineAlert,
  OutlineButton,
  PasswordInputField,
  PrimaryButton,
} from "../../src/components/ui";
import {
  validateConfirmPassword,
  validateNewPassword,
} from "../../src/lib/auth/validation";
import { useAuth } from "../../src/providers/mobile-auth-provider";
import { useTheme } from "../../src/theme";

export default function ResetPasswordScreen() {
  const { theme } = useTheme();
  const { status, updatePassword } = useAuth();
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [errors, setErrors] = useState<{ password?: string | null; confirm?: string | null }>({});
  const [notice, setNotice] = useState<{ readonly tone: "success" | "error"; readonly message: string } | null>(null);

  const canReset = status === "recovery" || status === "authenticated";

  const handleSubmit = async () => {
    if (submitting || !canReset) return;
    const pErr = validateNewPassword(password) ?? null;
    const cErr = validateConfirmPassword(password, confirmPassword) ?? null;
    setErrors({ password: pErr, confirm: cErr });
    setNotice(null);
    if (pErr || cErr) return;

    setSubmitting(true);
    try {
      const res = await updatePassword(password);
      if (res.ok) {
        setNotice({ tone: "success", message: res.message ?? "Password updated." });
        return;
      }
      setNotice({ tone: "error", message: res.message ?? "Unable to update password." });
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <AppScreen keyboardAware scrollable>
      <AppHeader
        title="Reset Password"
        subtitle="Set a new password for your Ruumivo account"
        onBack={() => router.replace("/(auth)/login")}
      />

      {!canReset ? (
        <InlineAlert
          tone="warning"
          title="Recovery Session Missing"
          message="This recovery link is missing, expired, or has already been used. Request a fresh password reset link."
        />
      ) : null}

      {notice ? (
        <InlineAlert
          tone={notice.tone}
          title={notice.tone === "success" ? "Password Updated" : "Update Failed"}
          message={notice.message}
        />
      ) : null}

      <View style={{ gap: theme.spacing.md }}>
        <PasswordInputField
          label="New password"
          required
          editable={canReset}
          helperText="Minimum 8 characters"
          value={password}
          onChangeText={setPassword}
          error={errors.password}
        />
        <PasswordInputField
          label="Confirm new password"
          required
          editable={canReset}
          value={confirmPassword}
          onChangeText={setConfirmPassword}
          error={errors.confirm}
        />
      </View>

      <View style={{ gap: theme.spacing.sm }}>
        <PrimaryButton
          label="Save New Password"
          fullWidth
          disabled={!canReset}
          loading={submitting}
          onPress={() => void handleSubmit()}
        />
        <OutlineButton
          label={canReset ? "Continue to App" : "Request New Reset Link"}
          fullWidth
          onPress={() =>
            router.replace(canReset ? "/(tabs)" : "/(auth)/forgot-password")
          }
        />
      </View>
    </AppScreen>
  );
}
