"use client";

import Link from "next/link";
import { useActionState, useState, type FormEvent, type ReactNode } from "react";
import { AuthForm } from "@/components/auth/auth-form";
import { FormError } from "@/components/auth/form-error";
import { FormStatus } from "@/components/auth/form-status";
import { PasswordInput } from "@/components/auth/password-input";
import { PasswordRequirements } from "@/components/auth/password-requirements";
import { Button } from "@/components/ui";
import {
  updatePasswordAction,
  type ResetPasswordActionState,
} from "@/lib/auth/actions";
import {
  validateConfirmPassword,
  validateNewPassword,
} from "@/lib/validation/auth";

export type ResetPasswordRecoveryStatus =
  | "unconfigured"
  | "unverified"
  | "valid"
  | "invalid_or_expired"
  | "error"
  | "success";

export interface ResetPasswordFormProps {
  readonly recoveryStatus?: ResetPasswordRecoveryStatus;
}

interface ResetPasswordErrors {
  readonly password?: string;
  readonly confirmPassword?: string;
}

const INITIAL_RESET_STATE: ResetPasswordActionState = {
  status: "idle",
};

/**
 * Interactive reset-password form requiring a server-verified Supabase recovery session (`amr: recovery`).
 */
export function ResetPasswordForm({
  recoveryStatus = "unverified",
}: ResetPasswordFormProps) {
  const [serverState, formAction, isPending] = useActionState(
    updatePasswordAction,
    INITIAL_RESET_STATE,
  );
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [clientErrors, setClientErrors] = useState<ResetPasswordErrors>({});
  const [clientFormError, setClientFormError] = useState<string | undefined>(
    undefined,
  );
  const [dismissServerFeedback, setDismissServerFeedback] = useState(false);

  const effectiveStatus: ResetPasswordRecoveryStatus =
    serverState.status === "success"
      ? "success"
      : serverState.status === "invalid_or_expired"
        ? "invalid_or_expired"
        : serverState.status === "error" && !dismissServerFeedback
          ? "error"
          : recoveryStatus;

  const canAttemptReset = effectiveStatus === "valid";

  const activeErrors: ResetPasswordErrors = {
    password:
      clientErrors.password ??
      (dismissServerFeedback ? undefined : serverState.fieldErrors?.password),
    confirmPassword:
      clientErrors.confirmPassword ??
      (dismissServerFeedback
        ? undefined
        : serverState.fieldErrors?.confirmPassword),
  };

  const activeFormError =
    clientFormError ??
    (dismissServerFeedback ? undefined : serverState.formError);

  const handlePasswordChange = (value: string) => {
    setPassword(value);
    setClientFormError(undefined);
    setDismissServerFeedback(true);
    setClientErrors({
      password: value.length > 0 ? validateNewPassword(value) : undefined,
      confirmPassword:
        confirmPassword.length > 0
          ? validateConfirmPassword(value, confirmPassword)
          : undefined,
    });
  };

  const handleConfirmPasswordChange = (value: string) => {
    setConfirmPassword(value);
    setClientFormError(undefined);
    setDismissServerFeedback(true);
    setClientErrors((prev) => ({
      ...prev,
      confirmPassword:
        value.length > 0 ? validateConfirmPassword(password, value) : undefined,
    }));
  };

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    if (!canAttemptReset) {
      event.preventDefault();
      return;
    }

    const nextErrors: ResetPasswordErrors = {
      password: validateNewPassword(password),
      confirmPassword: validateConfirmPassword(password, confirmPassword),
    };

    setClientErrors(nextErrors);

    if (nextErrors.password || nextErrors.confirmPassword) {
      event.preventDefault();
      setDismissServerFeedback(true);
      setClientFormError("Please fix the highlighted fields before continuing.");
      return;
    }

    setClientFormError(undefined);
    setDismissServerFeedback(false);
  };

  const renderStateBanner = (): {
    readonly statusBanner?: ReactNode;
    readonly errorBanner?: ReactNode;
  } => {
    switch (effectiveStatus) {
      case "valid":
        return {
          statusBanner: (
            <FormStatus
              tone="info"
              title="Verified Recovery Session"
              message="Enter and confirm your new password below."
            />
          ),
          errorBanner: <FormError message={activeFormError} />,
        };
      case "invalid_or_expired":
        return {
          errorBanner: (
            <FormError
              title="Invalid or Expired Reset Link"
              message={
                activeFormError ??
                "This password reset link is invalid, expired, or has already been used. Request a fresh reset link to continue."
              }
            />
          ),
        };
      case "error":
        return {
          errorBanner: (
            <FormError
              title="Unable to Update Password"
              message={
                activeFormError ??
                "We could not update your password right now. Please request a new reset link or try again."
              }
            />
          ),
        };
      case "success":
        return {
          statusBanner: (
            <FormStatus
              tone="success"
              title="Password Updated"
              message={
                serverState.message ??
                "Your password has been updated. Existing sessions on other devices may remain active until signed out separately."
              }
            />
          ),
        };
      case "unconfigured":
        return {
          statusBanner: (
            <FormStatus
              tone="warning"
              title="Supabase Setup Required"
              message="Configure NEXT_PUBLIC_SUPABASE_URL and NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY in web/.env.local to verify recovery links."
            />
          ),
        };
      case "unverified":
      default:
        return {
          statusBanner: (
            <FormStatus
              tone="warning"
              title="Recovery Link Required"
              message="Open the password reset link sent to your email address before setting a new password."
            />
          ),
          errorBanner: <FormError message={activeFormError} />,
        };
    }
  };

  const { statusBanner, errorBanner } = renderStateBanner();

  return (
    <AuthForm
      eyebrow="ACCOUNT SECURITY"
      title="Set a New Password."
      description="Choose a strong new password to secure your account."
      statusBanner={statusBanner}
      errorBanner={errorBanner}
      footer={
        effectiveStatus === "success" ? (
          <div className="flex flex-wrap items-center justify-between gap-2 type-body-sm text-muted-foreground">
            <Link
              href="/dashboard"
              className="font-medium text-primary underline decoration-border-strong underline-offset-4 transition-colors duration-150 hover:text-primary-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
            >
              Continue to Dashboard
            </Link>
            <Link
              href="/"
              className="font-medium text-primary underline decoration-border-strong underline-offset-4 transition-colors duration-150 hover:text-primary-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
            >
              Back to Home
            </Link>
          </div>
        ) : (
          <div className="flex flex-wrap items-center justify-between gap-2 type-body-sm text-muted-foreground">
            <Link
              href="/forgot-password"
              className="font-medium text-primary underline decoration-border-strong underline-offset-4 transition-colors duration-150 hover:text-primary-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
            >
              Request reset link
            </Link>
            <Link
              href="/login"
              className="font-medium text-primary underline decoration-border-strong underline-offset-4 transition-colors duration-150 hover:text-primary-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
            >
              Back to Sign In
            </Link>
          </div>
        )
      }
      action={formAction}
      onSubmit={handleSubmit}
    >
      <PasswordInput
        name="newPassword"
        label="New password"
        placeholder="Enter a new password"
        autoComplete="new-password"
        required
        disabled={isPending || effectiveStatus === "success"}
        value={password}
        onChange={(event) => handlePasswordChange(event.target.value)}
        error={activeErrors.password}
      />

      <PasswordInput
        name="confirmPassword"
        label="Confirm new password"
        placeholder="Re-enter your new password"
        autoComplete="new-password"
        required
        disabled={isPending || effectiveStatus === "success"}
        value={confirmPassword}
        onChange={(event) => handleConfirmPasswordChange(event.target.value)}
        error={activeErrors.confirmPassword}
      />

      <PasswordRequirements
        password={password}
        confirmPassword={confirmPassword}
        showMatchRule
      />

      <div className="space-y-2">
        <Button
          type="submit"
          variant="primary"
          size="lg"
          fullWidth
          disabled={!canAttemptReset || isPending}
          title={
            canAttemptReset
              ? undefined
              : "Requires an active verified Supabase recovery link"
          }
        >
          {isPending ? "Updating Password..." : "Reset Password"}
        </Button>

        {!canAttemptReset && effectiveStatus !== "success" ? (
          <p className="text-center type-caption text-muted-foreground">
            Password submission stays disabled until you arrive via a valid
            password recovery link.
          </p>
        ) : null}
      </div>
    </AuthForm>
  );
}
