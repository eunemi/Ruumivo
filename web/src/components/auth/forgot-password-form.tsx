"use client";

import Link from "next/link";
import { useState, type FormEvent } from "react";
import { AuthForm } from "@/components/auth/auth-form";
import { FormError } from "@/components/auth/form-error";
import { FormStatus } from "@/components/auth/form-status";
import { Button, Input } from "@/components/ui";
import { validateEmail } from "@/lib/validation/auth";

/**
 * Client-side forgot-password request form (UI + email validation only).
 * Never claims a reset email was dispatched until Supabase Auth recovery is integrated.
 */
export function ForgotPasswordForm() {
  const [email, setEmail] = useState("");
  const [emailError, setEmailError] = useState<string | undefined>(undefined);
  const [pendingNotice, setPendingNotice] = useState<string | undefined>(
    undefined,
  );
  const [isSubmitting] = useState(false);

  const handleEmailChange = (value: string) => {
    setEmail(value);
    setPendingNotice(undefined);
    if (emailError) {
      setEmailError(validateEmail(value));
    }
  };

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();

    const nextEmailError = validateEmail(email);
    setEmailError(nextEmailError);

    if (nextEmailError) {
      setPendingNotice(undefined);
      return;
    }

    setPendingNotice(
      "Email format validated. Password reset delivery via Supabase Auth is pending integration — no reset email was sent.",
    );
  };

  return (
    <AuthForm
      eyebrow="PASSWORD RECOVERY"
      title="Forgot Your Password?"
      description="Enter your email address to request a password reset link."
      errorBanner={<FormError message={emailError} />}
      statusBanner={
        pendingNotice ? (
          <FormStatus
            tone="pending"
            title="Reset Delivery Pending Integration"
            message={pendingNotice}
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
        disabled={isSubmitting}
        value={email}
        onChange={(event) => handleEmailChange(event.target.value)}
        error={emailError}
      />

      <Button
        type="submit"
        variant="primary"
        size="lg"
        fullWidth
        disabled={isSubmitting}
      >
        {isSubmitting ? "Sending Reset Link..." : "Send Reset Link"}
      </Button>
    </AuthForm>
  );
}
