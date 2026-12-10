"use client";

import Link from "next/link";
import { useActionState, useState, type FormEvent } from "react";
import { AuthDivider } from "@/components/auth/auth-divider";
import { AuthForm } from "@/components/auth/auth-form";
import { FormError } from "@/components/auth/form-error";
import { FormStatus } from "@/components/auth/form-status";
import { PasswordInput } from "@/components/auth/password-input";
import { PasswordRequirements } from "@/components/auth/password-requirements";
import { Button, Input } from "@/components/ui";
import { signUpAction, type SignupActionState } from "@/lib/auth/actions";
import {
  validateConfirmPassword,
  validateEmail,
  validateFullName,
  validateNewPassword,
} from "@/lib/validation/auth";

export interface SignupFormProps {
  readonly isConfigured?: boolean;
}

interface SignupErrors {
  readonly fullName?: string;
  readonly email?: string;
  readonly password?: string;
  readonly confirmPassword?: string;
}

const INITIAL_SIGNUP_STATE: SignupActionState = {
  status: "idle",
};

/**
 * Interactive signup form wired to Supabase SSR account creation.
 */
export function SignupForm({ isConfigured = false }: SignupFormProps) {
  const [serverState, formAction, isPending] = useActionState(
    signUpAction,
    INITIAL_SIGNUP_STATE,
  );
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [clientErrors, setClientErrors] = useState<SignupErrors>({});
  const [clientFormError, setClientFormError] = useState<string | undefined>(
    undefined,
  );
  const [dismissServerFeedback, setDismissServerFeedback] = useState(false);

  const serverFieldErrors = dismissServerFeedback
    ? undefined
    : serverState.fieldErrors;

  const activeErrors: SignupErrors = {
    fullName: clientErrors.fullName ?? serverFieldErrors?.fullName,
    email: clientErrors.email ?? serverFieldErrors?.email,
    password: clientErrors.password ?? serverFieldErrors?.password,
    confirmPassword:
      clientErrors.confirmPassword ?? serverFieldErrors?.confirmPassword,
  };

  const activeFormError =
    clientFormError ??
    (dismissServerFeedback ? undefined : serverState.formError);

  const showConfirmationBanner =
    !dismissServerFeedback &&
    serverState.status === "confirmation_required" &&
    Boolean(serverState.message);

  const handleFullNameChange = (value: string) => {
    setFullName(value);
    setClientFormError(undefined);
    setDismissServerFeedback(true);
    if (clientErrors.fullName) {
      setClientErrors((prev) => ({
        ...prev,
        fullName: validateFullName(value),
      }));
    }
  };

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
    if (clientErrors.password || clientErrors.confirmPassword) {
      setClientErrors((prev) => ({
        ...prev,
        password: prev.password ? validateNewPassword(value) : undefined,
        confirmPassword: prev.confirmPassword
          ? validateConfirmPassword(value, confirmPassword)
          : undefined,
      }));
    }
  };

  const handleConfirmPasswordChange = (value: string) => {
    setConfirmPassword(value);
    setClientFormError(undefined);
    setDismissServerFeedback(true);
    if (clientErrors.confirmPassword) {
      setClientErrors((prev) => ({
        ...prev,
        confirmPassword: validateConfirmPassword(password, value),
      }));
    }
  };

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    const nextErrors: SignupErrors = {
      fullName: validateFullName(fullName),
      email: validateEmail(email),
      password: validateNewPassword(password),
      confirmPassword: validateConfirmPassword(password, confirmPassword),
    };

    setClientErrors(nextErrors);

    if (
      nextErrors.fullName ||
      nextErrors.email ||
      nextErrors.password ||
      nextErrors.confirmPassword
    ) {
      event.preventDefault();
      setDismissServerFeedback(true);
      setClientFormError("Please fix the highlighted fields before continuing.");
      return;
    }

    setClientFormError(undefined);
    setDismissServerFeedback(false);
  };

  return (
    <AuthForm
      eyebrow="GET STARTED"
      title="Create Your Dream Space."
      description="Join Ruumivo and discover a new way to imagine your home."
      statusBanner={
        showConfirmationBanner && serverState.message ? (
          <FormStatus
            tone="info"
            title="Check Your Email to Confirm"
            message={serverState.message}
          />
        ) : !isConfigured ? (
          <FormStatus
            tone="warning"
            title="Supabase Setup Required"
            message="Configure NEXT_PUBLIC_SUPABASE_URL and NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY in web/.env.local to register accounts."
          />
        ) : null
      }
      errorBanner={<FormError message={activeFormError} />}
      footer={
        <div className="space-y-4">
          <AuthDivider label="Existing member?" />
          <p className="text-center type-body-sm text-muted-foreground">
            Already have an account?{" "}
            <Link
              href="/login"
              className="font-medium text-primary underline decoration-border-strong underline-offset-4 transition-colors duration-150 hover:text-primary-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
            >
              Sign in
            </Link>
          </p>
        </div>
      }
      action={formAction}
      onSubmit={handleSubmit}
    >
      <Input
        name="fullName"
        type="text"
        label="Full name"
        placeholder="Ananya Sharma"
        autoComplete="name"
        required
        disabled={isPending}
        value={fullName}
        onChange={(event) => handleFullNameChange(event.target.value)}
        error={activeErrors.fullName}
      />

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
        error={activeErrors.email}
      />

      <PasswordInput
        name="password"
        label="Password"
        placeholder="Create a password"
        autoComplete="new-password"
        required
        disabled={isPending}
        value={password}
        onChange={(event) => handlePasswordChange(event.target.value)}
        error={activeErrors.password}
      />

      <PasswordInput
        name="confirmPassword"
        label="Confirm password"
        placeholder="Re-enter your password"
        autoComplete="new-password"
        required
        disabled={isPending}
        value={confirmPassword}
        onChange={(event) => handleConfirmPasswordChange(event.target.value)}
        error={activeErrors.confirmPassword}
      />

      <PasswordRequirements
        password={password}
        confirmPassword={confirmPassword}
        showMatchRule
      />

      <div className="rounded-xl border border-border bg-secondary/45 px-3.5 py-3">
        <p className="type-caption text-muted-foreground">
          Terms of Service and Privacy Policy consent will be required before
          public launch. Legal pages ({"/terms"} and {"/privacy"}) are currently
          pending review.
        </p>
      </div>

      <Button
        type="submit"
        variant="primary"
        size="lg"
        fullWidth
        disabled={isPending}
      >
        {isPending ? "Creating Account..." : "Create Account"}
      </Button>
    </AuthForm>
  );
}
