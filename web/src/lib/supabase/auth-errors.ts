import {
  isAuthError,
  isAuthRetryableFetchError,
  isAuthSessionMissingError,
} from "@supabase/auth-js";

function isRateLimited(error: unknown): boolean {
  if (!isAuthError(error)) {
    return false;
  }

  return (
    error.status === 429 ||
    error.code === "over_request_rate_limit" ||
    error.code === "over_email_send_rate_limit"
  );
}

/**
 * Maps Supabase login errors without exposing account existence or raw server internals.
 */
export function mapSignInError(error: unknown): string {
  if (isAuthRetryableFetchError(error)) {
    return "Unable to reach the authentication service right now. Check your connection and try again.";
  }

  if (isRateLimited(error)) {
    return "Too many sign-in attempts. Please wait a moment and try again.";
  }

  if (isAuthError(error)) {
    switch (error.code) {
      case "email_not_confirmed":
        return "Verify your email address using the confirmation link sent to your inbox before signing in.";
      case "invalid_credentials":
      case "user_not_found":
      case "email_address_invalid":
        return "Invalid email address or password.";
      case "user_banned":
        return "This account cannot sign in right now. Please contact support.";
      case "email_provider_disabled":
        return "Email sign-in is currently unavailable.";
      default:
        break;
    }
  }

  return "Unable to sign in right now. Please try again.";
}

/**
 * Maps Supabase signup errors safely without revealing confirmed account status.
 */
export function mapSignUpError(error: unknown): {
  readonly message: string;
  readonly ambiguousExistingAccount?: boolean;
} {
  if (isAuthRetryableFetchError(error)) {
    return {
      message:
        "Unable to reach the authentication service right now. Check your connection and try again.",
    };
  }

  if (isRateLimited(error)) {
    return {
      message:
        "Too many signup requests right now. Please wait a moment before trying again.",
    };
  }

  if (isAuthError(error)) {
    switch (error.code) {
      case "weak_password":
        return {
          message:
            "Choose a stronger password that meets project security requirements (at least 8 characters and not commonly compromised).",
        };
      case "user_already_exists":
      case "email_exists":
        return {
          message:
            "If this email address is eligible, confirmation instructions have been sent. Otherwise, try signing in or resetting your password.",
          ambiguousExistingAccount: true,
        };
      case "email_address_invalid":
      case "email_address_not_authorized":
        return {
          message:
            "Please enter a valid, supported email address to create an account.",
        };
      case "signup_disabled":
      case "email_provider_disabled":
        return {
          message: "New account registrations are currently unavailable.",
        };
      default:
        break;
    }
  }

  return {
    message: "Unable to create your account right now. Please try again.",
  };
}

/**
 * Maps password reset request failures that must be surfaced (rate limits / network)
 * while letting unknown/existing accounts fall back to a generic non-enumerating notice.
 */
export function mapPasswordResetRequestError(error: unknown): string | null {
  if (isAuthRetryableFetchError(error)) {
    return "Unable to reach the authentication service right now. Check your connection and try again.";
  }

  if (isRateLimited(error)) {
    return "Too many reset requests right now. Please wait a moment before trying again.";
  }

  if (isAuthError(error) && error.code === "email_provider_disabled") {
    return "Email password recovery is currently unavailable.";
  }

  return null;
}

/**
 * Maps password update errors inside an authorized recovery flow.
 */
export function mapPasswordUpdateError(error: unknown): {
  readonly message: string;
  readonly sessionExpired: boolean;
} {
  if (isAuthRetryableFetchError(error)) {
    return {
      message:
        "Unable to reach the authentication service right now. Check your connection and try again.",
      sessionExpired: false,
    };
  }

  if (isRateLimited(error)) {
    return {
      message:
        "Too many password update attempts right now. Please wait a moment and try again.",
      sessionExpired: false,
    };
  }

  if (
    isAuthSessionMissingError(error) ||
    (isAuthError(error) &&
      (error.code === "session_not_found" ||
        error.code === "session_expired" ||
        error.code === "bad_jwt"))
  ) {
    return {
      message:
        "Your recovery session is missing or has expired. Request a fresh password reset link.",
      sessionExpired: true,
    };
  }

  if (isAuthError(error)) {
    switch (error.code) {
      case "same_password":
        return {
          message: "Choose a new password that differs from your current password.",
          sessionExpired: false,
        };
      case "weak_password":
        return {
          message:
            "Choose a stronger password (at least 8 characters and not commonly compromised).",
          sessionExpired: false,
        };
      case "reauthentication_needed":
        return {
          message:
            "This recovery session needs fresh verification. Request a new password reset link.",
          sessionExpired: true,
        };
      default:
        break;
    }
  }

  return {
    message: "Unable to update your password right now. Please try again.",
    sessionExpired: false,
  };
}

/**
 * Maps errors during an authenticated password change where current password proof is required.
 */
export function mapAuthenticatedPasswordChangeError(error: unknown): {
  readonly message: string;
  readonly invalidCurrentPassword?: boolean;
} {
  if (isAuthRetryableFetchError(error)) {
    return {
      message:
        "Unable to reach the authentication service right now. Check your connection and try again.",
    };
  }

  if (isRateLimited(error)) {
    return {
      message:
        "Too many password change attempts. Please wait a moment and try again.",
    };
  }

  if (isAuthError(error)) {
    switch (error.code) {
      case "invalid_credentials":
        return {
          message: "Your current password is incorrect.",
          invalidCurrentPassword: true,
        };
      case "same_password":
        return {
          message:
            "Choose a new password that differs from your current password.",
        };
      case "weak_password":
        return {
          message:
            "Choose a stronger password (at least 8 characters and not commonly compromised).",
        };
      case "reauthentication_needed":
        return {
          message:
            "Supabase requires fresh email verification before changing your password on older sessions. Sign out and sign back in, or use Reset Password.",
        };
      case "session_not_found":
      case "session_expired":
      case "bad_jwt":
        return {
          message:
            "Your session has expired. Please sign in again before changing your password.",
        };
      default:
        break;
    }
  }

  return {
    message: "Unable to update your password right now. Please try again.",
  };
}
