/**
 * Anti-enumeration Supabase auth error mappers mirroring `web/src/lib/supabase/auth-errors.ts`.
 * Never reflects raw server internals, tokens, or confirmed account existence.
 */

interface AuthErrorLike {
  readonly code?: unknown;
  readonly status?: unknown;
  readonly name?: unknown;
}

function asErrorLike(err: unknown): AuthErrorLike {
  return err && typeof err === "object" ? (err as AuthErrorLike) : {};
}

function isNetworkFailure(err: AuthErrorLike): boolean {
  return (
    err.name === "AuthRetryableFetchError" ||
    err.name === "TypeError" ||
    err.status === 0
  );
}

function isRateLimited(err: AuthErrorLike): boolean {
  return (
    err.status === 429 ||
    err.code === "over_request_rate_limit" ||
    err.code === "over_email_send_rate_limit"
  );
}

export function mapSignInError(error: unknown): string {
  const err = asErrorLike(error);
  if (isNetworkFailure(err)) {
    return "Unable to reach the authentication service right now. Check your connection and try again.";
  }
  if (isRateLimited(err)) {
    return "Too many sign-in attempts. Please wait a moment and try again.";
  }
  switch (err.code) {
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
      return "Unable to sign in right now. Please try again.";
  }
}

export function mapSignUpError(error: unknown): {
  readonly message: string;
  readonly ambiguousExistingAccount: boolean;
} {
  const err = asErrorLike(error);
  if (isNetworkFailure(err)) {
    return {
      message: "Unable to reach the authentication service right now. Check your connection and try again.",
      ambiguousExistingAccount: false,
    };
  }
  if (isRateLimited(err)) {
    return {
      message: "Too many signup requests right now. Please wait a moment before trying again.",
      ambiguousExistingAccount: false,
    };
  }
  switch (err.code) {
    case "weak_password":
      return {
        message: "Choose a stronger password (at least 8 characters and not commonly compromised).",
        ambiguousExistingAccount: false,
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
        message: "Please enter a valid, supported email address to create an account.",
        ambiguousExistingAccount: false,
      };
    case "signup_disabled":
    case "email_provider_disabled":
      return {
        message: "New account registrations are currently unavailable.",
        ambiguousExistingAccount: false,
      };
    default:
      return {
        message: "Unable to create your account right now. Please try again.",
        ambiguousExistingAccount: false,
      };
  }
}

export function mapPasswordResetRequestError(error: unknown): string | null {
  const err = asErrorLike(error);
  if (isNetworkFailure(err)) {
    return "Unable to reach the authentication service right now. Check your connection and try again.";
  }
  if (isRateLimited(err)) {
    return "Too many reset requests right now. Please wait a moment before trying again.";
  }
  if (err.code === "email_provider_disabled") {
    return "Email password recovery is currently unavailable.";
  }
  return null;
}

export function mapPasswordUpdateError(error: unknown): {
  readonly message: string;
  readonly sessionExpired: boolean;
} {
  const err = asErrorLike(error);
  if (isNetworkFailure(err)) {
    return {
      message: "Unable to reach the authentication service right now. Check your connection and try again.",
      sessionExpired: false,
    };
  }
  if (isRateLimited(err)) {
    return {
      message: "Too many password update attempts right now. Please wait a moment and try again.",
      sessionExpired: false,
    };
  }
  if (
    err.name === "AuthSessionMissingError" ||
    err.code === "session_not_found" ||
    err.code === "session_expired" ||
    err.code === "bad_jwt"
  ) {
    return {
      message: "Your recovery session is missing or has expired. Request a fresh password reset link.",
      sessionExpired: true,
    };
  }
  switch (err.code) {
    case "same_password":
      return {
        message: "Choose a new password that differs from your current password.",
        sessionExpired: false,
      };
    case "weak_password":
      return {
        message: "Choose a stronger password (at least 8 characters and not commonly compromised).",
        sessionExpired: false,
      };
    case "reauthentication_needed":
      return {
        message: "This recovery session needs fresh verification. Request a new password reset link.",
        sessionExpired: true,
      };
    default:
      return {
        message: "Unable to update your password right now. Please try again.",
        sessionExpired: false,
      };
  }
}
