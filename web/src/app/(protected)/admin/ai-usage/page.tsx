import type { Metadata } from "next";
import { AdminAiUsagePanel } from "@/components/admin/admin-ai-usage-panel";

export const dynamic = "force-dynamic";

export const metadata: Metadata = {
  title: "AI Cost Monitoring — Ruumivo",
  robots: {
    index: false,
    follow: false,
  },
};

/**
 * Protected route rendering only the fail-closed gated admin panel while trusted RBAC
 * authorization remains unconfigured (`PART 12.13`). Performs zero service-role queries.
 */
export default async function AdminAiUsagePage() {
  return <AdminAiUsagePanel />;
}
