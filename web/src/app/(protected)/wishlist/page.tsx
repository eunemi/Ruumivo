import type { Metadata } from "next";
import { WishlistWorkspace } from "@/components/wishlist/wishlist-workspace";
import { requireUser } from "@/lib/supabase/guards";

export const dynamic = "force-dynamic";

export const metadata: Metadata = {
  title: "Wishlist & Favorites | Ruumivo",
  robots: { index: false, follow: false },
};

export default async function WishlistPage() {
  await requireUser({ nextPath: "/wishlist" });
  const backendConfigured = Boolean(process.env.RUUMIVO_API_BASE_URL?.trim());
  return <WishlistWorkspace backendConfigured={backendConfigured} />;
}
