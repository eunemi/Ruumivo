import type { Metadata } from "next";
import { ShoppingListWorkspace } from "@/components/shopping-list/shopping-list-workspace";
import { requireUser } from "@/lib/supabase/guards";

export const dynamic = "force-dynamic";

export const metadata: Metadata = {
  title: "Shopping Lists | Ruumivo",
  robots: { index: false, follow: false },
};

export default async function ShoppingListPage() {
  await requireUser({ nextPath: "/shopping-list" });
  const backendConfigured = Boolean(process.env.RUUMIVO_API_BASE_URL?.trim());
  return <ShoppingListWorkspace backendConfigured={backendConfigured} />;
}
