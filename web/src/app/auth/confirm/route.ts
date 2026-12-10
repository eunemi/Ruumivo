import type { EmailOtpType } from "@supabase/auth-js";
import { NextResponse, type NextRequest } from "next/server";
import { DEFAULT_AUTHENTICATED_ROUTE } from "@/config/routes";
import { hasRecoveryAmr } from "@/lib/supabase/auth-context";
import { isSupabaseConfigured } from "@/lib/supabase/env";
import { getAuthOrigin, sanitizeInternalRedirect } from "@/lib/supabase/redirects";
import { createSupabaseServerClient } from "@/lib/supabase/server";

const ALLOWED_OTP_TYPES: ReadonlySet<EmailOtpType> = new Set<EmailOtpType>([
  "signup",
  "email",
  "recovery",
  "email_change",
]);

function createNoStoreRedirect(target: URL): NextResponse {
  const response = NextResponse.redirect(target);
  response.headers.set("Cache-Control", "private, no-store");
  return response;
}

/**
 * Handles Supabase SSR email verification and password recovery redirects.
 * Supports both token_hash OTP verification (`verifyOtp`) and PKCE code exchange (`exchangeCodeForSession`).
 */
export async function GET(request: NextRequest): Promise<NextResponse> {
  const searchParams = request.nextUrl.searchParams;
  const tokenHash = searchParams.get("token_hash");
  const rawType = searchParams.get("type");
  const code = searchParams.get("code");
  const nextPath = sanitizeInternalRedirect(
    searchParams.get("next"),
    `${DEFAULT_AUTHENTICATED_ROUTE}?auth=verified`,
  );

  const isRecoveryTarget =
    rawType === "recovery" || nextPath.startsWith("/reset-password");

  const redirectOrigin = getAuthOrigin(request.headers) ?? request.nextUrl.origin;

  if (!isSupabaseConfigured()) {
    const configErrorUrl = new URL(
      isRecoveryTarget
        ? "/reset-password?recovery_error=invalid_or_expired"
        : "/login?auth_error=config_missing",
      redirectOrigin,
    );
    return createNoStoreRedirect(configErrorUrl);
  }

  const supabase = await createSupabaseServerClient();

  if (tokenHash && rawType) {
    const otpType = rawType as EmailOtpType;
    if (!ALLOWED_OTP_TYPES.has(otpType)) {
      const invalidTypeUrl = new URL(
        isRecoveryTarget
          ? "/reset-password?recovery_error=invalid_or_expired"
          : "/login?auth_error=verification_failed",
        redirectOrigin,
      );
      return createNoStoreRedirect(invalidTypeUrl);
    }

    const { error } = await supabase.auth.verifyOtp({
      type: otpType,
      token_hash: tokenHash,
    });

    if (!error) {
      if (otpType === "recovery") {
        return createNoStoreRedirect(
          new URL("/reset-password", redirectOrigin),
        );
      }

      return createNoStoreRedirect(new URL(nextPath, redirectOrigin));
    }

    const failedOtpUrl = new URL(
      otpType === "recovery"
        ? "/reset-password?recovery_error=invalid_or_expired"
        : "/login?auth_error=verification_failed",
      redirectOrigin,
    );
    return createNoStoreRedirect(failedOtpUrl);
  }

  if (code) {
    const { error } = await supabase.auth.exchangeCodeForSession(code);
    if (!error) {
      const { data: claimsData } = await supabase.auth.getClaims();
      if (hasRecoveryAmr(claimsData?.claims?.amr)) {
        return createNoStoreRedirect(
          new URL("/reset-password", redirectOrigin),
        );
      }

      return createNoStoreRedirect(new URL(nextPath, redirectOrigin));
    }
  }

  const fallbackErrorUrl = new URL(
    isRecoveryTarget
      ? "/reset-password?recovery_error=invalid_or_expired"
      : "/login?auth_error=verification_failed",
    redirectOrigin,
  );
  return createNoStoreRedirect(fallbackErrorUrl);
}
