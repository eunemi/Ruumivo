"use server";

import { revalidatePath } from "next/cache";
import { isAuthRetryableFetchError } from "@supabase/auth-js";
import { mapAuthenticatedPasswordChangeError } from "@/lib/supabase/auth-errors";
import { isSupabaseConfigured } from "@/lib/supabase/env";
import { createSupabaseServerClient } from "@/lib/supabase/server";
import {
  validateConfirmPassword,
  validateLoginPassword,
  validateNewPassword,
} from "@/lib/validation/auth";
import {
  isSupportedCurrency,
  isSupportedLocale,
  validateProfileFullName,
  type SupportedCurrency,
  type SupportedLocale,
} from "@/lib/validation/profile";

export interface ProfileSettingsActionState {
  readonly status: "idle" | "error" | "success";
  readonly formError?: string;
  readonly message?: string;
  readonly fieldError?: string;
  readonly savedFullName?: string;
}

export interface PreferencesActionState {
  readonly status: "idle" | "error" | "success";
  readonly formError?: string;
  readonly message?: string;
  readonly fieldErrors?: {
    readonly currency?: string;
    readonly locale?: string;
  };
  readonly savedCurrency?: SupportedCurrency;
  readonly savedLocale?: SupportedLocale;
}

export interface ChangePasswordActionState {
  readonly status: "idle" | "error" | "success";
  readonly formError?: string;
  readonly message?: string;
  readonly fieldErrors?: {
    readonly currentPassword?: string;
    readonly newPassword?: string;
    readonly confirmPassword?: string;
  };
}

function getStringField(formData: FormData, key: string): string {
  const value = formData.get(key);
  return typeof value === "string" ? value : "";
}

/**
 * Updates only the verified authenticated user's permitted `full_name` column under RLS.
 */
export async function updateProfileNameAction(
  _prevState: ProfileSettingsActionState,
  formData: FormData,
): Promise<ProfileSettingsActionState> {
  const rawName = getStringField(formData, "fullName");
  const { normalized, error: nameError } = validateProfileFullName(rawName);

  if (nameError) {
    return {
      status: "error",
      formError: "Please review your full name before saving.",
      fieldError: nameError,
    };
  }

  if (!isSupabaseConfigured()) {
    return {
      status: "error",
      formError: "Profile settings require a configured Supabase project.",
    };
  }

  try {
    const supabase = await createSupabaseServerClient();
    const {
      data: { user },
      error: userError,
    } = await supabase.auth.getUser();

    if (userError) {
      if (isAuthRetryableFetchError(userError)) {
        return {
          status: "error",
          formError:
            "Authentication service is temporarily unavailable. Please try again shortly.",
        };
      }

      return {
        status: "error",
        formError: "Your session has expired. Please sign in again.",
      };
    }

    if (!user) {
      return {
        status: "error",
        formError: "Sign in to update your profile.",
      };
    }

    const { data: updatedProfile, error: updateError } = await supabase
      .from("profiles")
      .update({ full_name: normalized })
      .eq("id", user.id)
      .select("full_name")
      .single();

    if (updateError || !updatedProfile) {
      return {
        status: "error",
        formError:
          "Unable to save your profile right now. Please try again shortly.",
      };
    }

    revalidatePath("/", "layout");
    return {
      status: "success",
      message: "Your profile has been updated.",
      savedFullName: updatedProfile.full_name ?? normalized,
    };
  } catch {
    return {
      status: "error",
      formError:
        "Unable to save your profile right now. Please try again shortly.",
    };
  }
}

/**
 * Persists strictly allowlisted `preferred_currency` and `preferred_locale` values for the authenticated user.
 */
export async function updatePreferencesAction(
  _prevState: PreferencesActionState,
  formData: FormData,
): Promise<PreferencesActionState> {
  const currencyInput = getStringField(formData, "preferredCurrency").trim();
  const localeInput = getStringField(formData, "preferredLocale").trim();

  const currencyError = isSupportedCurrency(currencyInput)
    ? undefined
    : "Choose a supported display currency.";
  const localeError = isSupportedLocale(localeInput)
    ? undefined
    : "Choose a supported language and regional format.";

  if (currencyError || localeError) {
    return {
      status: "error",
      formError: "Please choose valid preference values before saving.",
      fieldErrors: {
        currency: currencyError,
        locale: localeError,
      },
    };
  }

  if (!isSupabaseConfigured()) {
    return {
      status: "error",
      formError: "Preferences require a configured Supabase project.",
    };
  }

  try {
    const supabase = await createSupabaseServerClient();
    const {
      data: { user },
      error: userError,
    } = await supabase.auth.getUser();

    if (userError) {
      if (isAuthRetryableFetchError(userError)) {
        return {
          status: "error",
          formError:
            "Authentication service is temporarily unavailable. Please try again shortly.",
        };
      }

      return {
        status: "error",
        formError: "Your session has expired. Please sign in again.",
      };
    }

    if (!user) {
      return {
        status: "error",
        formError: "Sign in to update your preferences.",
      };
    }

    const { data: updated, error: updateError } = await supabase
      .from("profiles")
      .update({
        preferred_currency: currencyInput,
        preferred_locale: localeInput,
      })
      .eq("id", user.id)
      .select("preferred_currency, preferred_locale")
      .single();

    if (updateError || !updated) {
      return {
        status: "error",
        formError:
          "Unable to save your preferences right now. Please try again shortly.",
      };
    }

    revalidatePath("/", "layout");
    return {
      status: "success",
      message: "Your currency and locale preferences have been saved.",
      savedCurrency: currencyInput as SupportedCurrency,
      savedLocale: localeInput as SupportedLocale,
    };
  } catch {
    return {
      status: "error",
      formError:
        "Unable to save your preferences right now. Please try again shortly.",
    };
  }
}

/**
 * Verifies the user's current password via Supabase Auth before applying a new password.
 * Never logs or persists raw password values.
 */
export async function changePasswordAction(
  _prevState: ChangePasswordActionState,
  formData: FormData,
): Promise<ChangePasswordActionState> {
  const currentPassword = getStringField(formData, "currentPassword");
  const newPassword = getStringField(formData, "newPassword");
  const confirmPassword = getStringField(formData, "confirmPassword");

  const currentPasswordError = validateLoginPassword(currentPassword);
  const newPasswordError = validateNewPassword(newPassword);
  const confirmPasswordError = validateConfirmPassword(
    newPassword,
    confirmPassword,
  );

  const sameAsCurrentError =
    !newPasswordError && currentPassword && newPassword === currentPassword
      ? "Choose a new password that differs from your current password."
      : undefined;

  if (
    currentPasswordError ||
    newPasswordError ||
    sameAsCurrentError ||
    confirmPasswordError
  ) {
    return {
      status: "error",
      formError: "Please review the highlighted password fields.",
      fieldErrors: {
        currentPassword: currentPasswordError,
        newPassword: newPasswordError ?? sameAsCurrentError,
        confirmPassword: confirmPasswordError,
      },
    };
  }

  if (!isSupabaseConfigured()) {
    return {
      status: "error",
      formError: "Password updates require a configured Supabase project.",
    };
  }

  try {
    const supabase = await createSupabaseServerClient();
    const {
      data: { user },
      error: userError,
    } = await supabase.auth.getUser();

    if (userError) {
      const mapped = mapAuthenticatedPasswordChangeError(userError);
      return {
        status: "error",
        formError: mapped.message,
      };
    }

    if (!user || !user.email) {
      return {
        status: "error",
        formError:
          "Password verification requires a verified email-and-password account session.",
      };
    }

    const providers = Array.isArray(user.app_metadata?.providers)
      ? user.app_metadata.providers
      : [];
    const hasEmailPasswordIdentity =
      providers.length === 0 ||
      providers.includes("email") ||
      user.app_metadata?.provider === "email";

    if (!hasEmailPasswordIdentity) {
      return {
        status: "error",
        formError:
          "This account signs in through an external identity provider rather than a password.",
      };
    }

    // Reauthenticate with the user's verified email + current password proof before mutation.
    const { error: reauthError } = await supabase.auth.signInWithPassword({
      email: user.email,
      password: currentPassword,
    });

    if (reauthError) {
      const mapped = mapAuthenticatedPasswordChangeError(reauthError);
      return {
        status: "error",
        formError: mapped.invalidCurrentPassword
          ? "Your current password could not be verified."
          : mapped.message,
        fieldErrors: mapped.invalidCurrentPassword
          ? { currentPassword: mapped.message }
          : undefined,
      };
    }

    const { error: updateError } = await supabase.auth.updateUser({
      password: newPassword,
    });

    if (updateError) {
      const mapped = mapAuthenticatedPasswordChangeError(updateError);
      return {
        status: "error",
        formError: mapped.message,
      };
    }

    revalidatePath("/", "layout");
    return {
      status: "success",
      message:
        "Your password has been updated. Existing sessions on other devices remain active until signed out separately.",
    };
  } catch {
    return {
      status: "error",
      formError: "Unable to update your password right now. Please try again.",
    };
  }
}
