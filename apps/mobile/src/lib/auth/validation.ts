/**
 * Shared mobile auth input validation mirroring `web/src/lib/validation/auth.ts`.
 * Preserves password characters without trimming or silent truncation.
 */

export const MIN_PASSWORD_LENGTH = 8;

export function validateFullName(value: string): string | undefined {
  const trimmed = value.trim();
  if (trimmed.length === 0) return "Enter your full name.";
  if (trimmed.length > 120) return "Full name must be 120 characters or fewer.";
  return undefined;
}

export function validateEmail(value: string): string | undefined {
  const trimmed = value.trim();
  if (trimmed.length === 0) return "Enter your email address.";
  if (trimmed.length > 254) return "Email address must be 254 characters or fewer.";
  if (!/^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(trimmed)) {
    return "Enter a valid email address.";
  }
  return undefined;
}

export function validateLoginPassword(value: string): string | undefined {
  if (value.length === 0) return "Enter your password.";
  return undefined;
}

export function validateNewPassword(value: string): string | undefined {
  if (value.length === 0) return "Create a password.";
  if (value.length < MIN_PASSWORD_LENGTH) {
    return `Password must be at least ${MIN_PASSWORD_LENGTH} characters.`;
  }
  return undefined;
}

export function validateConfirmPassword(
  password: string,
  confirmPassword: string,
): string | undefined {
  if (confirmPassword.length === 0) return "Confirm your password.";
  if (confirmPassword !== password) return "Passwords do not match.";
  return undefined;
}
