import { router } from "expo-router";
import { useState } from "react";
import { View } from "react-native";
import {
  AppHeader,
  AppScreen,
  Checkbox,
  FormErrorMessage,
  InlineAlert,
  OutlineButton,
  PasswordInputField,
  PrimaryButton,
  TextInputField,
} from "../../src/components/ui";
import {
  validateConfirmPassword,
  validateEmail,
  validateFullName,
  validateNewPassword,
} from "../../src/lib/auth/validation";
import { useAuth } from "../../src/providers/mobile-auth-provider";
import { useTheme } from "../../src/theme";

export default function SignupScreen() {
  const { theme } = useTheme();
  const { signUp, status } = useAuth();

  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [acknowledged, setAcknowledged] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [errors, setErrors] = useState<Record<string, string | null>>({});
  const [formErr, setFormErr] = useState<string | null>(null);

  const handleSubmit = async () => {
    if (submitting) return;
    const nextErrors = {
      fullName: validateFullName(fullName) ?? null,
      email: validateEmail(email) ?? null,
      password: validateNewPassword(password) ?? null,
      confirmPassword: validateConfirmPassword(password, confirmPassword) ?? null,
      ack: acknowledged ? null : "Confirm that you understand legal policies are pending finalization.",
    };
    setErrors(nextErrors);
    setFormErr(null);
    if (Object.values(nextErrors).some(Boolean)) return;

    setSubmitting(true);
    try {
      const res = await signUp({ fullName, email, password });
      if (res.ok && res.status === "email_verification_required") {
        router.replace("/(auth)/verify-email");
        return;
      }
      if (res.ok) {
        router.replace("/(tabs)");
        return;
      }
      setFormErr(res.message ?? "Unable to create your account right now.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <AppScreen keyboardAware scrollable>
      <AppHeader
        title="Create Account"
        subtitle="Uses your shared Ruumivo Supabase account & profile"
        onBack={() => router.back()}
      />

      {status === "unavailable" ? (
        <InlineAlert
          tone="warning"
          title="Backend Unconfigured"
          message="Supabase public credentials are missing in this environment; live registration stays disabled."
        />
      ) : null}

      {formErr ? <InlineAlert tone="error" title="Registration Error" message={formErr} /> : null}

      <View style={{ gap: theme.spacing.md }}>
        <TextInputField
          label="Full name"
          required
          autoComplete="name"
          value={fullName}
          onChangeText={setFullName}
          error={errors.fullName}
        />
        <TextInputField
          label="Email address"
          required
          keyboardType="email-address"
          autoCapitalize="none"
          autoComplete="email"
          value={email}
          onChangeText={setEmail}
          error={errors.email}
        />
        <PasswordInputField
          label="Password"
          required
          helperText="Minimum 8 characters"
          value={password}
          onChangeText={setPassword}
          error={errors.password}
        />
        <PasswordInputField
          label="Confirm password"
          required
          value={confirmPassword}
          onChangeText={setConfirmPassword}
          error={errors.confirmPassword}
        />

        <View style={{ gap: theme.spacing.xs }}>
          <Checkbox
            label="I understand Ruumivo Privacy Policy and Terms of Service pages are still being finalized before public launch."
            checked={acknowledged}
            onChange={setAcknowledged}
          />
          <FormErrorMessage message={errors.ack} />
        </View>
      </View>

      <View style={{ gap: theme.spacing.sm }}>
        <PrimaryButton
          label="Create Account"
          fullWidth
          loading={submitting}
          onPress={() => void handleSubmit()}
        />
        <OutlineButton
          label="Already have an account? Sign In"
          fullWidth
          onPress={() => router.replace("/(auth)/login")}
        />
      </View>
    </AppScreen>
  );
}
