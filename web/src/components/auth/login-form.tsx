"use client";

import Link from "next/link";
import { useState, type FormEvent } from "react";
import { AuthDivider } from "@/components/auth/auth-divider";
import { AuthForm } from "@/components/auth/auth-form";
import { FormError } from "@/components/auth/form-error";
import { FormStatus } from "@/components/auth/form-status";
import { PasswordInput } from "@/components/auth/password-input";
import { Button, Input } from "@/components/ui";
import { validateEmail, validateLoginPassword } from "@/lib/validation/auth";

interface LoginErrors {
  readonly email?: string;
  readonly password?: string;
}

/**
 * Client-side interactive login form (UI + validation foundation only).
 * Live Supabase Auth sign-in will replace the pending-integration status on submit.
 */
export function LoginForm() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [errors, setErrors] = useState<LoginErrors>({});
  const [formError, setFormError] = useState<string | undefined>(undefined);
  const [pendingNotice, setPendingNotice] = useState<string | undefined>(
    undefined,
  );
  const [isSubmitting] = useState(false);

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
    if (errors.password) {
      setErrors((prev) => ({
        ...prev,
        password: validateLoginPassword(value),
      }));
    }
  };

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();

    const nextErrors: LoginErrors = {
      email: validateEmail(email),
      password: validateLoginPassword(password),
    };

    setErrors(nextErrors);

    if (nextErrors.email || nextErrors.password) {
      setPendingNotice(undefined);
      setFormError("Please review the highlighted fields before continuing.");
      return;
    }

    setFormError(undefined);
    setPendingNotice(
      "Validation passed. Live sign-in with Supabase Auth is pending integration in the next authentication phase — no session was created.",
    );
  };

  return (
    <AuthForm
      eyebrow="ACCOUNT ACCESS"
      title="Welcome Back."
      description="Sign in to continue designing the spaces you love."
      errorBanner={<FormError message={formError} />}
      statusBanner={
        pendingNotice ? (
          <FormStatus
            tone="pending"
            title="Authentication Integration Pending"
            message={pendingNotice}
          />
        ) : null
      }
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
        error={errors.email}
      />

      <PasswordInput
        name="password"
        label="Password"
        placeholder="Enter your password"
        autoComplete="current-password"
        required
        disabled={isSubmitting}
        value={password}
        onChange={(event) => handlePasswordChange(event.target.value)}
        error={errors.password}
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
        disabled={isSubmitting}
      >
        {isSubmitting ? "Signing In..." : "Sign In"}
      </Button>
    </AuthForm>
  );
}
