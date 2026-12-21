import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { WishlistWorkspace } from "@/components/wishlist/wishlist-workspace";
import { isValidUuid } from "@/lib/designer/validation";
import { requireUser } from "@/lib/supabase/guards";

export const dynamic = "force-dynamic";

export const metadata: Metadata = {
  title: "Wishlist Collection | Ruumivo",
  robots: { index: false, follow: false },
};

interface WishlistDetailPageProps {
  readonly params: Promise<{ readonly wishlistId: string }>;
}

export default async function WishlistDetailPage({ params }: WishlistDetailPageProps) {
  const { wishlistId } = await params;
  if (!isValidUuid(wishlistId)) {
    notFound();
  }
  await requireUser({ nextPath: `/wishlist/${wishlistId}` });
  const backendConfigured = Boolean(process.env.RUUMIVO_API_BASE_URL?.trim());
  return (
    <WishlistWorkspace
      backendConfigured={backendConfigured}
      initialWishlistId={wishlistId}
    />
  );
}
