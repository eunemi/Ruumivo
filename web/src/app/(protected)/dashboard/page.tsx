import type { Metadata } from "next";
import Link from "next/link";
import { FormStatus } from "@/components/auth/form-status";
import { LogoutButton } from "@/components/auth/logout-button";
import { Badge, buttonVariants, Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui";
import { requireVerifiedProfile } from "@/lib/supabase/guards";

export const dynamic = "force-dynamic";

export const metadata: Metadata = {
  title: "Dashboard Checkpoint — Ruumivo",
  description: "Authenticated workspace entry verification checkpoint for Ruumivo.",
  robots: {
    index: false,
    follow: false,
  },
};

interface DashboardPageProps {
  readonly searchParams: Promise<{
    readonly auth?: string;
  }>;
}

/**
 * Minimal internal checkpoint verifying protected-route access control and SSR session restoration.
 * Full project management and room designer interfaces belong to upcoming milestones.
 */
export default async function DashboardPage({ searchParams }: DashboardPageProps) {
  const [session, resolvedParams] = await Promise.all([
    requireVerifiedProfile({ nextPath: "/dashboard" }),
    searchParams,
  ]);

  const showEmailVerifiedNotice = resolvedParams.auth === "verified";

  return (
    <div className="mx-auto max-w-2xl space-y-6">
      {showEmailVerifiedNotice ? (
        <FormStatus
          tone="success"
          title="Email Verified"
          message="Your email address has been confirmed and your protected session is active."
        />
      ) : null}

      <Card elevation="sm" padding="lg">
        <CardHeader className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <Badge variant="primary">Protected Access Checkpoint</Badge>
            <span className="type-caption text-muted-foreground">
              Authenticated SSR Session
            </span>
          </div>

          <CardTitle className="type-h1">
            Welcome, {session.displayName}.
          </CardTitle>

          <CardDescription>
            This internal checkpoint confirms that server-side session
            verification, cookie refresh, and protected route guards are
            operating cleanly. Project management, room uploads, and the AI
            design studio remain scheduled for upcoming development phases.
          </CardDescription>
        </CardHeader>

        <CardContent className="space-y-6">
          <div className="rounded-xl border border-border bg-background px-4 py-3.5">
            <dl className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <dt className="type-caption text-muted-foreground">Display Name</dt>
                <dd className="type-body-sm font-medium text-foreground">
                  {session.displayName}
                </dd>
              </div>
              <div>
                <dt className="type-caption text-muted-foreground">Profile Record</dt>
                <dd className="type-body-sm font-medium text-foreground">
                  {session.profile
                    ? `Synced via RLS (${session.profile.preferredCurrency})`
                    : "Pending applied profile row"}
                </dd>
              </div>
            </dl>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <Link
              href="/"
              className={buttonVariants({ variant: "secondary", size: "md" })}
            >
              Return to Public Home
            </Link>
            <LogoutButton variant="primary" size="md" />
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
