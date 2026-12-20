import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { RuumivoWordmark } from "@/components/brand/ruumivo-wordmark";
import { LoginForm } from "@/components/auth/login-form";
import { Badge, Card } from "@/components/ui";
import { ADMIN_HOME_ROUTE } from "@/config/routes";
import { getVerifiedAuthContext } from "@/lib/supabase/auth-context";
import { sanitizeInternalRedirect } from "@/lib/supabase/redirects";

export const dynamic = "force-dynamic";

export const metadata: Metadata = {
  title: "Admin Sign In — Ruumivo",
  robots: {
    index: false,
    follow: false,
  },
};

interface AdminLoginPageProps {
  readonly searchParams: Promise<{
    readonly auth_error?: string;
    readonly next?: string;
  }>;
}

/**
 * Dedicated administrative sign-in presentation reusing the single Supabase Auth
 * identity system (zero separate password store or public admin registration).
 */
export default async function AdminLoginPage({
  searchParams,
}: AdminLoginPageProps) {
  const [authContext, resolvedParams] = await Promise.all([
    getVerifiedAuthContext(),
    searchParams,
  ]);

  const rawNext = sanitizeInternalRedirect(resolvedParams.next, ADMIN_HOME_ROUTE);
  const redirectTo = rawNext.startsWith("/admin") ? rawNext : ADMIN_HOME_ROUTE;

  if (authContext.user) {
    redirect(redirectTo);
  }

  return (
    <main className="flex min-h-screen flex-col items-center justify-center bg-background px-4 py-12">
      <div className="w-full max-w-md space-y-6">
        <div className="flex flex-col items-center space-y-3 text-center">
          <RuumivoWordmark />
          <Badge variant="neutral">Authorized Administrators Only</Badge>
          <p className="type-body-sm text-muted-foreground">
            Sign in with your verified Supabase account. Administrative privileges are resolved exclusively on the server.
          </p>
        </div>

        <Card padding="lg" elevation="sm" className="bg-surface">
          <LoginForm
            isConfigured={authContext.configured}
            initialError={
              resolvedParams.auth_error === "config_missing"
                ? "Supabase authentication is not configured in this environment."
                : undefined
            }
            initialNotice="Multi-factor verification (aal2) is required for sensitive role and policy changes."
            redirectTo={redirectTo}
          />
        </Card>
      </div>
    </main>
  );
}
