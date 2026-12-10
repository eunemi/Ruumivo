"use server";

import { revalidatePath } from "next/cache";
import { headers } from "next/headers";
import { redirect } from "next/navigation";
import { DEFAULT_AUTHENTICATED_ROUTE } from "@/config/routes";
import { hasRecoveryAmr } from "@/lib/supabase/auth-context";
import {
  mapPasswordResetRequestError,
  mapPasswordUpdateError,
  mapSignInError,
  mapSignUpError,
} from "@/lib/supabase/auth-errors";
import { isSupabaseConfigured } from "@/lib/supabase/env";
import {
  getAuthOrigin,
  sanitizeInternalRedirect,
} from "@/lib/supabase/redirects";
import { createSupabaseServerClient } from "@/lib/supabase/server";
import {
  validateConfirmPassword,
  validateEmail,
  validateFullName,
  validateLoginPassword,
  validateNewPassword,
} from "@/lib/validation/auth";

export interface LoginActionState {
  readonly status: "idle" | "error";
  readonly formError?: string;
  readonly fieldErrors?: {
    readonly email?: string;
    readonly password?: string;
  };
}

export interface SignupActionState {
  readonly status: "idle" | "error" | "confirmation_required";
  readonly formError?: string;
  readonly message?: string;
  readonly fieldErrors?: {
    readonly fullName?: string;
    readonly email?: string;
    readonly password?: string;
    readonly confirmPassword?: string;
  };
}

export interface ForgotPasswordActionState {
  readonly status: "idle" | "error" | "submitted";
  readonly formError?: string;
  readonly message?: string;
  readonly fieldError?: string;
}

export interface ResetPasswordActionState {
  readonly status: "idle" | "error" | "invalid_or_expired" | "success";
  readonly formError?: string;
  readonly message?: string;
  readonly fieldErrors?: {
    readonly password?: string;
    readonly confirmPassword?: string;
  };
}

const CONFIGURATION_MISSING_ERROR =
  "Authentication is not configured yet. Add Supabase project credentials in web/.env.local to sign in.";

function getStringField(formData: FormData, key: string): string {
  const value = formData.get(key);
  return typeof value === "string" ? value : "";
}

/**
 * Authenticates an existing user via Supabase SSR email + password sign-in.
 */
export async function signInAction(
  _prevState: LoginActionState,
  formData: FormData,
): Promise<LoginActionState> {
  const email = getStringField(formData, "email").trim();
  const password = getStringField(formData, "password");
  const nextTarget = sanitizeInternalRedirect(
    getStringField(formData, "next"),
    DEFAULT_AUTHENTICATED_ROUTE,
  );

  const emailError = validateEmail(email);
  const passwordError = validateLoginPassword(password);

  if (emailError || passwordError) {
    return {
      status: "error",
      formError: "Please review the highlighted fields before continuing.",
      fieldErrors: {
        email: emailError,
        password: passwordError,
      },
    };
  }

  if (!isSupabaseConfigured()) {
    return {
      status: "error",
      formError: CONFIGURATION_MISSING_ERROR,
    };
  }

  let isAuthenticated = false;

  try {
    const supabase = await createSupabaseServerClient();
    const { data, error } = await supabase.auth.signInWithPassword({
      email,
      password,
    });

    if (error || !data.user) {
      return {
        status: "error",
        formError: mapSignInError(error),
      };
    }

    isAuthenticated = true;
  } catch {
    return {
      status: "error",
      formError:
        "Unable to complete sign-in right now. Please try again shortly.",
    };
  }

  if (isAuthenticated) {
    revalidatePath("/", "layout");
    redirect(nextTarget);
  }

  return { status: "idle" };
}

/**
 * Registers a new user account via Supabase SSR while delegating profile row creation
 * cleanly to the PostgreSQL `on_auth_user_created` trigger.
 */
export async function signUpAction(
  _prevState: SignupActionState,
  formData: FormData,
): Promise<SignupActionState> {
  const fullNameRaw = getStringField(formData, "fullName");
  const fullName = fullNameRaw.trim();
  const email = getStringField(formData, "email").trim();
  const password = getStringField(formData, "password");
  const confirmPassword = getStringField(formData, "confirmPassword");

  const fullNameError = validateFullName(fullNameRaw);
  const emailError = validateEmail(email);
  const passwordError = validateNewPassword(password);
  const confirmPasswordError = validateConfirmPassword(
    password,
    confirmPassword,
  );

  if (
    fullNameError ||
    emailError ||
    passwordError ||
    confirmPasswordError
  ) {
    return {
      status: "error",
      formError: "Please fix the highlighted fields before continuing.",
      fieldErrors: {
        fullName: fullNameError,
        email: emailError,
        password: passwordError,
        confirmPassword: confirmPasswordError,
      },
    };
  }

  if (!isSupabaseConfigured()) {
    return {
      status: "error",
      formError:
        "Registration is not configured yet. Add Supabase project credentials in web/.env.local to create an account.",
    };
  }

  const origin = getAuthOrigin(await headers());
  if (!origin) {
    return {
      status: "error",
      formError:
        "Application URL (NEXT_PUBLIC_SITE_URL) must be configured before sending confirmation links.",
    };
  }

  let hasActiveSession = false;

  try {
    const supabase = await createSupabaseServerClient();
    const { data, error } = await supabase.auth.signUp({
      email,
      password,
      options: {
        emailRedirectTo: `${origin}/auth/confirm`,
        data: {
          full_name: fullName,
        },
      },
    });

    if (error) {
      const mapped = mapSignUpError(error);
      if (mapped.ambiguousExistingAccount) {
        return {
          status: "confirmation_required",
          message: mapped.message,
        };
      }
      return {
        status: "error",
        formError: mapped.message,
      };
    }

    if (data.session && data.user) {
      // Verify RLS-scoped profile compatibility without creating duplicate rows or bypassing RLS.
      await supabase
        .from("profiles")
        .select("id, full_name")
        .eq("id", data.user.id)
        .maybeSingle();

      hasActiveSession = true;
    }
  } catch {
    return {
      status: "error",
      formError:
        "Unable to complete registration right now. Please try again shortly.",
    };
  }

  if (hasActiveSession) {
    revalidatePath("/", "layout");
    redirect(DEFAULT_AUTHENTICATED_ROUTE);
  }

  return {
    status: "confirmation_required",
    message:
      "If this email address is eligible for registration, a confirmation link has been sent to your inbox. Confirm your email before signing in.",
  };
}

/**
 * Requests a Supabase password recovery email using a validated allowlisted redirect URL.
 */
export async function requestPasswordResetAction(
  _prevState: ForgotPasswordActionState,
  formData: FormData,
): Promise<ForgotPasswordActionState> {
  const email = getStringField(formData, "email").trim();
  const emailError = validateEmail(email);

  if (emailError) {
    return {
      status: "error",
      fieldError: emailError,
      formError: emailError,
    };
  }

  if (!isSupabaseConfigured()) {
    return {
      status: "error",
      formError:
        "Password recovery is not configured yet. Add Supabase project credentials in web/.env.local first.",
    };
  }

  const origin = getAuthOrigin(await headers());
  if (!origin) {
    return {
      status: "error",
      formError:
        "Application URL (NEXT_PUBLIC_SITE_URL) must be configured before requesting recovery emails.",
    };
  }

  try {
    const supabase = await createSupabaseServerClient();
    const { error } = await supabase.auth.resetPasswordForEmail(email, {
      redirectTo: `${origin}/auth/confirm?next=/reset-password`,
    });

    if (error) {
      const blockingError = mapPasswordResetRequestError(error);
      if (blockingError) {
        return {
          status: "error",
          formError: blockingError,
        };
      }
    }
  } catch {
    return {
      status: "error",
      formError:
        "Unable to process your reset request right now. Please try again shortly.",
    };
  }

  return {
    status: "submitted",
    message:
      "If an account exists for this email address, you will receive password reset instructions.",
  };
}

/**
 * Updates the user's password only after server-side validation AND verification
 * that the caller holds a live session authenticated via a recovery flow (`amr: recovery`).
 */
export async function updatePasswordAction(
  _prevState: ResetPasswordActionState,
  formData: FormData,
): Promise<ResetPasswordActionState> {
  const newPassword = getStringField(formData, "newPassword");
  const confirmPassword = getStringField(formData, "confirmPassword");

  const passwordError = validateNewPassword(newPassword);
  const confirmPasswordError = validateConfirmPassword(
    newPassword,
    confirmPassword,
  );

  if (passwordError || confirmPasswordError) {
    return {
      status: "error",
      formError: "Please fix the highlighted fields before continuing.",
      fieldErrors: {
        password: passwordError,
        confirmPassword: confirmPasswordError,
      },
    };
  }

  if (!isSupabaseConfigured()) {
    return {
      status: "invalid_or_expired",
      formError:
        "Password recovery is not configured yet. Add Supabase project credentials in web/.env.local first.",
    };
  }

  try {
    const supabase = await createSupabaseServerClient();
    const {
      data: { user },
      error: userError,
    } = await supabase.auth.getUser();

    if (userError || !user) {
      return {
        status: "invalid_or_expired",
        formError:
          "Your password reset link is missing, expired, or already used. Request a fresh reset link.",
      };
    }

    const { data: claimsData, error: claimsError } =
      await supabase.auth.getClaims();

    if (claimsError || !hasRecoveryAmr(claimsData?.claims?.amr)) {
      return {
        status: "invalid_or_expired",
        formError:
          "A verified password recovery link is required before changing your password here.",
      };
    }

    const { error: updateError } = await supabase.auth.updateUser({
      password: newPassword,
    });

    if (updateError) {
      const mapped = mapPasswordUpdateError(updateError);
      return {
        status: mapped.sessionExpired ? "invalid_or_expired" : "error",
        formError: mapped.message,
      };
    }
  } catch {
    return {
      status: "error",
      formError:
        "Unable to update your password right now. Please try again.",
    };
  }

  revalidatePath("/", "layout");
  return {
    status: "success",
    message:
      "Your password has been updated. Existing sessions on other devices may remain active until signed out separately.",
  };
}

/**
 * Ends the current browser session via POST Server Action and returns to the public landing page.
 */
export async function signOutAction(): Promise<void> {
  if (isSupabaseConfigured()) {
    try {
      const supabase = await createSupabaseServerClient();
      await supabase.auth.signOut({ scope: "local" });
    } catch {
      // Ensure local UI revalidates and redirects cleanly even on transient network failure.
    }
  }

  revalidatePath("/", "layout");
  redirect("/");
}
