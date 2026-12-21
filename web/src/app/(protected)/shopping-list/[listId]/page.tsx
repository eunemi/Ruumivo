import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { ShoppingListWorkspace } from "@/components/shopping-list/shopping-list-workspace";
import { isValidUuid } from "@/lib/designer/validation";
import { requireUser } from "@/lib/supabase/guards";

export const dynamic = "force-dynamic";

export const metadata: Metadata = {
  title: "Shopping List Detail | Ruumivo",
  robots: { index: false, follow: false },
};

interface ShoppingListDetailProps {
  readonly params: Promise<{ readonly listId: string }>;
}

export default async function ShoppingListDetailPage({ params }: ShoppingListDetailProps) {
  const { listId } = await params;
  if (!isValidUuid(listId)) notFound();
  await requireUser({ nextPath: `/shopping-list/${listId}` });
  const backendConfigured = Boolean(process.env.RUUMIVO_API_BASE_URL?.trim());
  return <ShoppingListWorkspace backendConfigured={backendConfigured} listId={listId} />;
}
