"use client";

import Link from "next/link";
import { useActionState, useState, type FormEvent } from "react";
import { AuthForm } from "@/components/auth/auth-form";
import { FormError } from "@/components/auth/form-error";
import { FormStatus } from "@/components/auth/form-status";
import { Button, Input } from "@/components/ui";
import {
  requestPasswordResetAction,
  type ForgotPasswordActionState,
} from "@/lib/auth/actions";
import { validateEmail } from "@/lib/validation/auth";

export interface ForgotPasswordFormProps {
  readonly isConfigured?: boolean;
}

const INITIAL_FORGOT_STATE: ForgotPasswordActionState = {
  status: "idle",
};

/**
 * Interactive forgot-password form invoking Supabase password recovery emails.
 */
export function ForgotPasswordForm({
  isConfigured = false,
}: ForgotPasswordFormProps) {
  const [serverState, formAction, isPending] = useActionState(
    requestPasswordResetAction,
    INITIAL_FORGOT_STATE,
  );
  const [email, setEmail] = useState("");
  const [clientEmailError, setClientEmailError] = useState<string | undefined>(
    undefined,
  );
  const [dismissServerFeedback, setDismissServerFeedback] = useState(false);

  const activeEmailError =
    clientEmailError ??
    (dismissServerFeedback ? undefined : serverState.fieldError);
  const activeFormError =
    clientEmailError ??
    (dismissServerFeedback ? undefined : serverState.formError);
  const showSubmittedNotice =
    !dismissServerFeedback &&
    serverState.status === "submitted" &&
    Boolean(serverState.message);

  const handleEmailChange = (value: string) => {
    setEmail(value);
    setDismissServerFeedback(true);
    if (clientEmailError) {
      setClientEmailError(validateEmail(value));
    }
  };

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    const nextEmailError = validateEmail(email);
    setClientEmailError(nextEmailError);

    if (nextEmailError) {
      event.preventDefault();
      setDismissServerFeedback(true);
      return;
    }

    setDismissServerFeedback(false);
  };

  return (
    <AuthForm
      eyebrow="PASSWORD RECOVERY"
      title="Forgot Your Password?"
      description="Enter your email address to request a password reset link."
      errorBanner={<FormError message={activeFormError} />}
      statusBanner={
        showSubmittedNotice && serverState.message ? (
          <FormStatus
            tone="info"
            title="Check Your Inbox"
            message={serverState.message}
          />
        ) : !isConfigured ? (
          <FormStatus
            tone="warning"
            title="Supabase Setup Required"
            message="Configure NEXT_PUBLIC_SUPABASE_URL and NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY in web/.env.local to send reset links."
          />
        ) : null
      }
      footer={
        <p className="text-center type-body-sm text-muted-foreground">
          Remembered your password?{" "}
          <Link
            href="/login"
            className="font-medium text-primary underline decoration-border-strong underline-offset-4 transition-colors duration-150 hover:text-primary-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
          >
            Back to Sign In
          </Link>
        </p>
      }
      action={formAction}
      onSubmit={handleSubmit}
    >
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

      <Button
        type="submit"
        variant="primary"
        size="lg"
        fullWidth
        disabled={isPending}
      >
        {isPending ? "Sending Reset Link..." : "Send Reset Link"}
      </Button>
    </AuthForm>
  );
}
