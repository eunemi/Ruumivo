import type { Metadata } from "next";
import { DashboardContent } from "@/components/dashboard/dashboard-content";
import { getDashboardOverviewData } from "@/lib/dashboard/data";

export const dynamic = "force-dynamic";

export const metadata: Metadata = {
  title: "Dashboard — Ruumivo",
  robots: {
    index: false,
    follow: false,
  },
};

export interface DashboardPageProps {
  readonly searchParams: Promise<Record<string, string | string[] | undefined>>;
}

/**
 * Authenticated user design studio overview backed by server-verified identity and RLS queries.
 */
export default async function DashboardPage({
  searchParams,
}: DashboardPageProps) {
  const [resolvedParams, overviewData] = await Promise.all([
    searchParams,
    getDashboardOverviewData(),
  ]);

  const showEmailVerifiedNotice = resolvedParams.auth === "verified";

  return (
    <DashboardContent
      data={overviewData}
      showEmailVerifiedNotice={showEmailVerifiedNotice}
    />
  );
}
