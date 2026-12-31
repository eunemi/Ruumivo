import { router, useLocalSearchParams } from "expo-router";
import { useState } from "react";
import { View } from "react-native";
import {
  AppHeader,
  AppScreen,
  InlineAlert,
  OutlineButton,
  PasswordInputField,
  PrimaryButton,
  TextButton,
  TextInputField,
} from "../../src/components/ui";
import { sanitizeMobileRedirect } from "../../src/lib/auth/redirects";
import { validateEmail, validateLoginPassword } from "../../src/lib/auth/validation";
import { useAuth } from "../../src/providers/mobile-auth-provider";
import { useTheme } from "../../src/theme";

export default function LoginScreen() {
  const { theme } = useTheme();
  const params = useLocalSearchParams<{ next?: string }>();
  const safeNext = sanitizeMobileRedirect(
    typeof params.next === "string" ? params.next : null,
    "/(tabs)",
  );
  const { signIn, status } = useAuth();

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [emailErr, setEmailErr] = useState<string | null>(null);
  const [passErr, setPassErr] = useState<string | null>(null);
  const [formErr, setFormErr] = useState<string | null>(null);

  const handleSubmit = async () => {
    if (submitting) return;
    const eErr = validateEmail(email) ?? null;
    const pErr = validateLoginPassword(password) ?? null;
    setEmailErr(eErr);
    setPassErr(pErr);
    setFormErr(null);
    if (eErr || pErr) return;

    setSubmitting(true);
    try {
      const res = await signIn(email, password);
      if (res.ok) {
        router.replace(safeNext as "/(tabs)");
        return;
      }
      if (res.status === "email_verification_required") {
        router.push("/(auth)/verify-email");
        return;
      }
      setFormErr(res.message ?? "Unable to sign in right now.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <AppScreen keyboardAware scrollable>
      <AppHeader
        title="Sign In"
        subtitle="Use your existing Ruumivo account"
        onBack={() => router.back()}
      />

      {status === "unavailable" ? (
        <InlineAlert
          tone="warning"
          title="Backend Unconfigured"
          message="Supabase public credentials are missing in this environment; live sign-in stays disabled."
        />
      ) : null}

      {formErr ? <InlineAlert tone="error" title="Sign-in Failed" message={formErr} /> : null}

      <View style={{ gap: theme.spacing.md }}>
        <TextInputField
          label="Email address"
          required
          keyboardType="email-address"
          autoCapitalize="none"
          autoComplete="email"
          value={email}
          onChangeText={setEmail}
          error={emailErr}
        />
        <PasswordInputField
          label="Password"
          required
          autoComplete="password"
          value={password}
          onChangeText={setPassword}
          error={passErr}
        />
      </View>

      <View style={{ gap: theme.spacing.sm }}>
        <PrimaryButton
          label="Sign In"
          fullWidth
          loading={submitting}
          onPress={() => void handleSubmit()}
        />
        <TextButton
          label="Forgot password?"
          fullWidth
          onPress={() => router.push("/(auth)/forgot-password")}
        />
        <OutlineButton
          label="Create an account"
          fullWidth
          onPress={() => router.push("/(auth)/signup")}
        />
      </View>
    </AppScreen>
  );
}
