import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { LoginForm } from "@/components/auth/login-form";
import { DEFAULT_AUTHENTICATED_ROUTE } from "@/config/routes";
import { getVerifiedAuthContext } from "@/lib/supabase/auth-context";
import { sanitizeInternalRedirect } from "@/lib/supabase/redirects";

export const dynamic = "force-dynamic";

export const metadata: Metadata = {
  title: "Sign In — Ruumivo",
  description:
    "Sign in to your Ruumivo account to access your interior design projects.",
  robots: {
    index: false,
    follow: false,
  },
};

interface LoginPageProps {
  readonly searchParams: Promise<{
    readonly auth_error?: string;
    readonly auth_reason?: string;
    readonly next?: string;
  }>;
}

const AUTH_ERROR_MESSAGES: Record<string, string> = {
  verification_failed:
    "Your verification link is invalid or has expired. Please request a new confirmation or sign in.",
  config_missing:
    "Supabase environment variables are not configured in this environment yet.",
};

const AUTH_REASON_NOTICES: Record<string, string> = {
  auth_required: "Please sign in to access that protected page.",
};

export default async function LoginPage({ searchParams }: LoginPageProps) {
  const [authContext, resolvedParams] = await Promise.all([
    getVerifiedAuthContext(),
    searchParams,
  ]);

  const redirectTo = sanitizeInternalRedirect(
    resolvedParams.next,
    DEFAULT_AUTHENTICATED_ROUTE,
  );

  if (authContext.user) {
    redirect(redirectTo);
  }

  const initialError = resolvedParams.auth_error
    ? AUTH_ERROR_MESSAGES[resolvedParams.auth_error]
    : undefined;

  const initialNotice = resolvedParams.auth_reason
    ? AUTH_REASON_NOTICES[resolvedParams.auth_reason]
    : undefined;

  return (
    <LoginForm
      isConfigured={authContext.configured}
      initialError={initialError}
      initialNotice={initialNotice}
      redirectTo={redirectTo}
    />
  );
}
