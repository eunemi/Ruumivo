import type { Metadata } from "next";
import type { ReactNode } from "react";
import { AppShell } from "@/components/dashboard/app-shell";
import { getUserInitials } from "@/lib/dashboard/formatters";
import { requireVerifiedProfile } from "@/lib/supabase/guards";

export const dynamic = "force-dynamic";

export const metadata: Metadata = {
  title: "Workspace — Ruumivo",
  robots: {
    index: false,
    follow: false,
  },
};

export interface ProtectedLayoutProps {
  readonly children: ReactNode;
}

/**
 * Shared server-verified route group layout wrapping protected pages in AppShell.
 * Sensitive pages and data loaders still verify user identity independently.
 */
export default async function ProtectedLayout({
  children,
}: ProtectedLayoutProps) {
  const session = await requireVerifiedProfile({ nextPath: "/dashboard" });

  return (
    <AppShell
      pageTitle="Overview"
      user={{
        displayName: session.displayName,
        initials: getUserInitials(session.displayName),
        email: session.user.email ?? null,
        avatarUrl: session.profile?.avatarUrl ?? null,
      }}
    >
      {children}
    </AppShell>
  );
}
