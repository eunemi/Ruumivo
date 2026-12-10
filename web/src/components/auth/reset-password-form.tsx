"use client";

import Link from "next/link";
import { useState, type FormEvent, type ReactNode } from "react";
import { AuthForm } from "@/components/auth/auth-form";
import { FormError } from "@/components/auth/form-error";
import { FormStatus } from "@/components/auth/form-status";
import { PasswordInput } from "@/components/auth/password-input";
import { PasswordRequirements } from "@/components/auth/password-requirements";
import { Button } from "@/components/ui";
import {
  validateConfirmPassword,
  validateNewPassword,
} from "@/lib/validation/auth";

export type ResetPasswordRecoveryStatus =
  | "unintegrated"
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

/**
 * Client-side reset-password form with explicit visual preparations for all recovery session states.
 * Defaults to `unintegrated` and keeps password submission disabled until Supabase recovery sessions exist.
 */
export function ResetPasswordForm({
  recoveryStatus = "unintegrated",
}: ResetPasswordFormProps) {
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [errors, setErrors] = useState<ResetPasswordErrors>({});
  const [formError, setFormError] = useState<string | undefined>(undefined);
  const [isSubmitting] = useState(false);

  const canAttemptReset = recoveryStatus === "valid";

  const handlePasswordChange = (value: string) => {
    setPassword(value);
    setFormError(undefined);
    setErrors({
      password: value.length > 0 ? validateNewPassword(value) : undefined,
      confirmPassword:
        confirmPassword.length > 0
          ? validateConfirmPassword(value, confirmPassword)
          : undefined,
    });
  };

  const handleConfirmPasswordChange = (value: string) => {
    setConfirmPassword(value);
    setFormError(undefined);
    setErrors((prev) => ({
      ...prev,
      confirmPassword:
        value.length > 0 ? validateConfirmPassword(password, value) : undefined,
    }));
  };

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();

    if (!canAttemptReset) {
      return;
    }

    const nextErrors: ResetPasswordErrors = {
      password: validateNewPassword(password),
      confirmPassword: validateConfirmPassword(password, confirmPassword),
    };

    setErrors(nextErrors);

    if (nextErrors.password || nextErrors.confirmPassword) {
      setFormError("Please fix the highlighted fields before continuing.");
      return;
    }

    setFormError(undefined);
  };

  const renderStateBanner = (): {
    readonly statusBanner?: ReactNode;
    readonly errorBanner?: ReactNode;
  } => {
    switch (recoveryStatus) {
      case "valid":
        return {
          statusBanner: (
            <FormStatus
              tone="info"
              title="Verified Recovery Session"
              message="Enter and confirm your new password below."
            />
          ),
          errorBanner: <FormError message={formError} />,
        };
      case "invalid_or_expired":
        return {
          errorBanner: (
            <FormError
              title="Invalid or Expired Reset Link"
              message="This password reset link is no longer valid. Request a fresh link to continue."
            />
          ),
        };
      case "error":
        return {
          errorBanner: (
            <FormError
              title="Unable to Update Password"
              message={
                formError ??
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
              message="Your password has been updated. You may now sign in with your new credentials."
            />
          ),
        };
      case "unintegrated":
      default:
        return {
          statusBanner: (
            <FormStatus
              tone="warning"
              title="Password Recovery Not Active Yet"
              message="Password updates require a verified Supabase Auth recovery session, which will be connected in the next authentication phase."
            />
          ),
          errorBanner: <FormError message={formError} />,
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
      }
      onSubmit={handleSubmit}
    >
      <PasswordInput
        name="newPassword"
        label="New password"
        placeholder="Enter a new password"
        autoComplete="new-password"
        required
        disabled={isSubmitting || recoveryStatus === "success"}
        value={password}
        onChange={(event) => handlePasswordChange(event.target.value)}
        error={errors.password}
      />

      <PasswordInput
        name="confirmPassword"
        label="Confirm new password"
        placeholder="Re-enter your new password"
        autoComplete="new-password"
        required
        disabled={isSubmitting || recoveryStatus === "success"}
        value={confirmPassword}
        onChange={(event) => handleConfirmPasswordChange(event.target.value)}
        error={errors.confirmPassword}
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
          disabled={!canAttemptReset || isSubmitting}
          title={
            canAttemptReset
              ? undefined
              : "Requires an active verified Supabase recovery session"
          }
        >
          {isSubmitting ? "Updating Password..." : "Reset Password"}
        </Button>

        {!canAttemptReset && recoveryStatus !== "success" ? (
          <p className="text-center type-caption text-muted-foreground">
            Password submission stays disabled until a verified recovery session
            is active.
          </p>
        ) : null}
      </div>
    </AuthForm>
  );
}
