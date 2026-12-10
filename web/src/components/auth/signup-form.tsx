"use client";

import Link from "next/link";
import { useState, type FormEvent } from "react";
import { AuthDivider } from "@/components/auth/auth-divider";
import { AuthForm } from "@/components/auth/auth-form";
import { FormError } from "@/components/auth/form-error";
import { FormStatus } from "@/components/auth/form-status";
import { PasswordInput } from "@/components/auth/password-input";
import { PasswordRequirements } from "@/components/auth/password-requirements";
import { Button, Input } from "@/components/ui";
import {
  validateConfirmPassword,
  validateEmail,
  validateFullName,
  validateNewPassword,
} from "@/lib/validation/auth";

interface SignupErrors {
  readonly fullName?: string;
  readonly email?: string;
  readonly password?: string;
  readonly confirmPassword?: string;
}

/**
 * Client-side interactive signup form (UI + validation foundation only).
 * Live Supabase account creation and legal policy consent links remain deferred.
 */
export function SignupForm() {
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [errors, setErrors] = useState<SignupErrors>({});
  const [formError, setFormError] = useState<string | undefined>(undefined);
  const [pendingNotice, setPendingNotice] = useState<string | undefined>(
    undefined,
  );
  const [isSubmitting] = useState(false);

  const handleFullNameChange = (value: string) => {
    setFullName(value);
    setPendingNotice(undefined);
    setFormError(undefined);
    if (errors.fullName) {
      setErrors((prev) => ({ ...prev, fullName: validateFullName(value) }));
    }
  };

  const handleEmailChange = (value: string) => {
    setEmail(value);
    setPendingNotice(undefined);
    setFormError(undefined);
    if (errors.email) {
      setErrors((prev) => ({ ...prev, email: validateEmail(value) }));
    }
  };

  const handlePasswordChange = (value: string) => {
    setPassword(value);
    setPendingNotice(undefined);
    setFormError(undefined);
    if (errors.password || errors.confirmPassword) {
      setErrors((prev) => ({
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
    setPendingNotice(undefined);
    setFormError(undefined);
    if (errors.confirmPassword) {
      setErrors((prev) => ({
        ...prev,
        confirmPassword: validateConfirmPassword(password, value),
      }));
    }
  };

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();

    const nextErrors: SignupErrors = {
      fullName: validateFullName(fullName),
      email: validateEmail(email),
      password: validateNewPassword(password),
      confirmPassword: validateConfirmPassword(password, confirmPassword),
    };

    setErrors(nextErrors);

    if (
      nextErrors.fullName ||
      nextErrors.email ||
      nextErrors.password ||
      nextErrors.confirmPassword
    ) {
      setPendingNotice(undefined);
      setFormError("Please fix the highlighted fields before continuing.");
      return;
    }

    setFormError(undefined);
    setPendingNotice(
      "Validation passed. Live registration with Supabase Auth is pending integration — no account was created.",
    );
  };

  return (
    <AuthForm
      eyebrow="GET STARTED"
      title="Create Your Dream Space."
      description="Join Ruumivo and discover a new way to imagine your home."
      errorBanner={<FormError message={formError} />}
      statusBanner={
        pendingNotice ? (
          <FormStatus
            tone="pending"
            title="Registration Integration Pending"
            message={pendingNotice}
          />
        ) : null
      }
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
      onSubmit={handleSubmit}
    >
      <Input
        name="fullName"
        type="text"
        label="Full name"
        placeholder="Ananya Sharma"
        autoComplete="name"
        required
        disabled={isSubmitting}
        value={fullName}
        onChange={(event) => handleFullNameChange(event.target.value)}
        error={errors.fullName}
      />

      <Input
        name="email"
        type="email"
        label="Email address"
        placeholder="you@example.com"
        autoComplete="email"
        inputMode="email"
        required
        disabled={isSubmitting}
        value={email}
        onChange={(event) => handleEmailChange(event.target.value)}
        error={errors.email}
      />

      <PasswordInput
        name="password"
        label="Password"
        placeholder="Create a password"
        autoComplete="new-password"
        required
        disabled={isSubmitting}
        value={password}
        onChange={(event) => handlePasswordChange(event.target.value)}
        error={errors.password}
      />

      <PasswordInput
        name="confirmPassword"
        label="Confirm password"
        placeholder="Re-enter your password"
        autoComplete="new-password"
        required
        disabled={isSubmitting}
        value={confirmPassword}
        onChange={(event) => handleConfirmPasswordChange(event.target.value)}
        error={errors.confirmPassword}
      />

      <PasswordRequirements
        password={password}
        confirmPassword={confirmPassword}
        showMatchRule
      />

      <div className="rounded-xl border border-border bg-secondary/45 px-3.5 py-3">
        <p className="type-caption text-muted-foreground">
          Terms of Service and Privacy Policy consent will be required before
          live account registration opens. Legal pages ({"/terms"} and{" "}
          {"/privacy"}) are currently pending public-launch review.
        </p>
      </div>

      <Button
        type="submit"
        variant="primary"
        size="lg"
        fullWidth
        disabled={isSubmitting}
      >
        {isSubmitting ? "Creating Account..." : "Create Account"}
      </Button>
    </AuthForm>
  );
}
