import type { ReactNode } from "react";
import { Footer } from "@/components/layout/footer";
import { Navbar } from "@/components/layout/navbar";
import { getUserInitials } from "@/lib/dashboard/formatters";
import {
  getNavbarDisplayLabel,
  getVerifiedAuthContext,
} from "@/lib/supabase/auth-context";

export interface CatalogueShellProps {
  readonly children: ReactNode;
}

/**
 * Shared public layout shell reusing Ruumivo's Navbar, Footer, skip link, and editorial canvas.
 * Browsable anonymously without redirecting to login.
 */
export async function CatalogueShell({ children }: CatalogueShellProps) {
  const authContext = await getVerifiedAuthContext();
  const displayName = getNavbarDisplayLabel(authContext);

  return (
    <div className="paper-grain flex min-h-screen flex-col bg-background text-foreground">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:top-4 focus:left-4 focus:z-50 focus:rounded-[4px] focus:border focus:border-primary focus:bg-surface focus:px-4 focus:py-2.5 focus:font-sans focus:text-sm focus:font-medium focus:text-foreground focus:shadow-[var(--shadow-elevated)]"
      >
        Skip to main content
      </a>
      <Navbar
        user={
          displayName
            ? {
                displayName,
                initials: getUserInitials(displayName),
                avatarUrl: authContext.profile?.avatarUrl ?? null,
              }
            : null
        }
      />
      <main id="main-content" tabIndex={-1} className="flex-1 outline-none">
        {children}
      </main>
      <Footer />
    </div>
  );
}
