import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { LoginForm } from "@/components/auth/login-form";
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
    readonly next?: string;
  }>;
}

const AUTH_ERROR_MESSAGES: Record<string, string> = {
  verification_failed:
    "Your verification link is invalid or has expired. Please request a new confirmation or sign in.",
  config_missing:
    "Supabase environment variables are not configured in this environment yet.",
};

export default async function LoginPage({ searchParams }: LoginPageProps) {
  const [authContext, resolvedParams] = await Promise.all([
    getVerifiedAuthContext(),
    searchParams,
  ]);

  const redirectTo = sanitizeInternalRedirect(resolvedParams.next, "/");

  if (authContext.user) {
    redirect(redirectTo);
  }

  const initialError = resolvedParams.auth_error
    ? AUTH_ERROR_MESSAGES[resolvedParams.auth_error]
    : undefined;

  return (
    <LoginForm
      isConfigured={authContext.configured}
      initialError={initialError}
      redirectTo={redirectTo}
    />
  );
}
