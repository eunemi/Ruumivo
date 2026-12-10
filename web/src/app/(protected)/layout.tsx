import type { Metadata } from "next";
import Link from "next/link";
import type { ReactNode } from "react";
import { LogoutButton } from "@/components/auth/logout-button";
import { RuumivoWordmark } from "@/components/brand/ruumivo-wordmark";
import { Container } from "@/components/ui";
import { requireVerifiedProfile } from "@/lib/supabase/guards";

export const dynamic = "force-dynamic";

export const metadata: Metadata = {
  title: "Workspace — Ruumivo",
  robots: {
    index: false,
    follow: false,
  },
};

interface ProtectedLayoutProps {
  readonly children: ReactNode;
}

/**
 * Shared protected application shell verifying server-side user identity on every render.
 * Child pages must also enforce authentication and resource ownership independently.
 */
export default async function ProtectedLayout({
  children,
}: ProtectedLayoutProps) {
  const session = await requireVerifiedProfile({ nextPath: "/dashboard" });

  return (
    <div className="min-h-screen bg-background text-foreground">
      <a
        href="#protected-main"
        className="sr-only focus:not-sr-only focus:fixed focus:top-4 focus:left-4 focus:z-50 focus:rounded-lg focus:border focus:border-primary focus:bg-surface focus:px-4 focus:py-2.5 focus:font-sans focus:text-sm focus:font-medium focus:text-foreground focus:shadow-[var(--shadow-elevated)]"
      >
        Skip to workspace content
      </a>

      <header className="sticky top-0 z-40 border-b border-border bg-background/95 text-foreground">
        <Container>
          <div className="flex h-16 items-center justify-between gap-4 lg:h-20">
            <div className="flex items-center gap-6">
              <Link
                href="/"
                aria-label="Ruumivo home"
                className="inline-flex shrink-0 items-center rounded-md py-1 focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-ring"
              >
                <RuumivoWordmark size="md" />
              </Link>

              <nav aria-label="Workspace navigation" className="hidden sm:flex sm:items-center sm:gap-5">
                <Link
                  href="/"
                  className="font-sans text-sm font-medium text-muted-foreground transition-colors duration-150 hover:text-foreground focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-ring"
                >
                  Home
                </Link>
                <Link
                  href="/dashboard"
                  className="font-sans text-sm font-medium text-foreground transition-colors duration-150 hover:text-primary focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-ring"
                >
                  Dashboard
                </Link>
              </nav>
            </div>

            <div className="flex items-center gap-3">
              <span
                aria-label={`Signed in as ${session.displayName}`}
                className="max-w-[160px] truncate rounded-full border border-border bg-secondary px-3 py-1 font-sans text-xs font-medium text-foreground"
                title={session.displayName}
              >
                {session.displayName}
              </span>
              <LogoutButton variant="outline" size="sm" />
            </div>
          </div>
        </Container>
      </header>

      <main
        id="protected-main"
        tabIndex={-1}
        className="py-10 outline-none sm:py-14 lg:py-16"
      >
        <Container>{children}</Container>
      </main>
    </div>
  );
}
