/**
 * Baseline minimum password length proposed for Ruumivo until Supabase project
 * password policy settings are finalized and synced with backend/Auth config.
 */
export const MIN_PASSWORD_LENGTH = 8;

/**
 * Validates signup full name without restricting international or Unicode scripts.
 */
export function validateFullName(value: string): string | undefined {
  const trimmed = value.trim();

  if (trimmed.length === 0) {
    return "Enter your full name.";
  }

  if (trimmed.length > 120) {
    return "Full name must be 120 characters or fewer.";
  }

  return undefined;
}

/**
 * Validates email addresses using lightweight structure checks without
 * rejecting valid modern TLDs, subdomains, or `+` aliases.
 */
export function validateEmail(value: string): string | undefined {
  const trimmed = value.trim();

  if (trimmed.length === 0) {
    return "Enter your email address.";
  }

  if (trimmed.length > 254) {
    return "Email address must be 254 characters or fewer.";
  }

  if (!/^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(trimmed)) {
    return "Enter a valid email address.";
  }

  return undefined;
}

/**
 * Validates login password presence without modifying, trimming, or truncating input.
 */
export function validateLoginPassword(value: string): string | undefined {
  if (value.length === 0) {
    return "Enter your password.";
  }

  return undefined;
}

/**
 * Validates new passwords for signup and recovery without trimming or silent truncation.
 */
export function validateNewPassword(value: string): string | undefined {
  if (value.length === 0) {
    return "Create a password.";
  }

  if (value.length < MIN_PASSWORD_LENGTH) {
    return `Password must be at least ${MIN_PASSWORD_LENGTH} characters.`;
  }

  return undefined;
}

/**
 * Validates exact match between password and confirmation fields.
 */
export function validateConfirmPassword(
  password: string,
  confirmPassword: string,
): string | undefined {
  if (confirmPassword.length === 0) {
    return "Confirm your password.";
  }

  if (confirmPassword !== password) {
    return "Passwords do not match.";
  }

  return undefined;
}
