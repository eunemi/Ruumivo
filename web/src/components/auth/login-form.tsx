"use client";

import Link from "next/link";
import { useActionState, useState, type FormEvent } from "react";
import { AuthDivider } from "@/components/auth/auth-divider";
import { AuthForm } from "@/components/auth/auth-form";
import { FormError } from "@/components/auth/form-error";
import { FormStatus } from "@/components/auth/form-status";
import { PasswordInput } from "@/components/auth/password-input";
import { Button, Input } from "@/components/ui";
import { DEFAULT_AUTHENTICATED_ROUTE } from "@/config/routes";
import { signInAction, type LoginActionState } from "@/lib/auth/actions";
import { validateEmail, validateLoginPassword } from "@/lib/validation/auth";

export interface LoginFormProps {
  readonly isConfigured?: boolean;
  readonly initialError?: string;
  readonly initialNotice?: string;
  readonly redirectTo?: string;
}

interface LoginErrors {
  readonly email?: string;
  readonly password?: string;
}

const INITIAL_LOGIN_STATE: LoginActionState = {
  status: "idle",
};

/**
 * Interactive login form wired to Supabase SSR authentication Server Actions.
 */
export function LoginForm({
  isConfigured = false,
  initialError,
  initialNotice,
  redirectTo = DEFAULT_AUTHENTICATED_ROUTE,
}: LoginFormProps) {
  const [serverState, formAction, isPending] = useActionState(
    signInAction,
    INITIAL_LOGIN_STATE,
  );
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [clientErrors, setClientErrors] = useState<LoginErrors>({});
  const [clientFormError, setClientFormError] = useState<string | undefined>(
    undefined,
  );
  const [dismissServerFeedback, setDismissServerFeedback] = useState(false);

  const activeEmailError =
    clientErrors.email ??
    (dismissServerFeedback ? undefined : serverState.fieldErrors?.email);
  const activePasswordError =
    clientErrors.password ??
    (dismissServerFeedback ? undefined : serverState.fieldErrors?.password);
  const activeFormError =
    clientFormError ??
    (dismissServerFeedback
      ? undefined
      : (serverState.formError ?? initialError));

  const handleEmailChange = (value: string) => {
    setEmail(value);
    setClientFormError(undefined);
    setDismissServerFeedback(true);
    if (clientErrors.email) {
      setClientErrors((prev) => ({ ...prev, email: validateEmail(value) }));
    }
  };

  const handlePasswordChange = (value: string) => {
    setPassword(value);
    setClientFormError(undefined);
    setDismissServerFeedback(true);
    if (clientErrors.password) {
      setClientErrors((prev) => ({
        ...prev,
        password: validateLoginPassword(value),
      }));
    }
  };

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    const nextErrors: LoginErrors = {
      email: validateEmail(email),
      password: validateLoginPassword(password),
    };

    setClientErrors(nextErrors);

    if (nextErrors.email || nextErrors.password) {
      event.preventDefault();
      setDismissServerFeedback(true);
      setClientFormError("Please review the highlighted fields before continuing.");
      return;
    }

    setClientFormError(undefined);
    setDismissServerFeedback(false);
  };

  return (
    <AuthForm
      eyebrow="ACCOUNT ACCESS"
      title="Welcome Back."
      description="Sign in to continue designing the spaces you love."
      statusBanner={
        !isConfigured ? (
          <FormStatus
            tone="warning"
            title="Supabase Setup Required"
            message="Configure NEXT_PUBLIC_SUPABASE_URL and NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY in web/.env.local to sign in."
          />
        ) : initialNotice && !activeFormError ? (
          <FormStatus
            tone="info"
            title="Sign In Required"
            message={initialNotice}
          />
        ) : null
      }
      errorBanner={<FormError message={activeFormError} />}
      footer={
        <div className="space-y-4">
          <AuthDivider label="New to Ruumivo?" />
          <p className="text-center type-body-sm text-muted-foreground">
            Ready to start a room project?{" "}
            <Link
              href="/signup"
              className="font-medium text-primary underline decoration-border-strong underline-offset-4 transition-colors duration-150 hover:text-primary-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
            >
              Create an account
            </Link>
          </p>
        </div>
      }
      action={formAction}
      onSubmit={handleSubmit}
    >
      <input type="hidden" name="next" value={redirectTo} />

      <Input
        name="email"
        type="email"
        label="Email address"
        placeholder="you@example.com"
        autoComplete="email"
        inputMode="email"
        required
        disabled={isPending}
        value={email}
        onChange={(event) => handleEmailChange(event.target.value)}
        error={activeEmailError}
      />

      <PasswordInput
        name="password"
        label="Password"
        placeholder="Enter your password"
        autoComplete="current-password"
        required
        disabled={isPending}
        value={password}
        onChange={(event) => handlePasswordChange(event.target.value)}
        error={activePasswordError}
        labelAction={
          <Link
            href="/forgot-password"
            className="type-caption font-medium text-primary underline decoration-border-strong underline-offset-4 transition-colors duration-150 hover:text-primary-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
          >
            Forgot password?
          </Link>
        }
      />

      <Button
        type="submit"
        variant="primary"
        size="lg"
        fullWidth
        disabled={isPending}
      >
        {isPending ? "Signing In..." : "Sign In"}
      </Button>
    </AuthForm>
  );
}
