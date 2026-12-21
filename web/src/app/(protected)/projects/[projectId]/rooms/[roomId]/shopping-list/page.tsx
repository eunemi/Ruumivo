import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { ShoppingListWorkspace } from "@/components/shopping-list/shopping-list-workspace";
import { isValidUuid } from "@/lib/designer/validation";
import { requireUser } from "@/lib/supabase/guards";

export const dynamic = "force-dynamic";

export const metadata: Metadata = {
  title: "Room Shopping List | Ruumivo",
  robots: { index: false, follow: false },
};

interface RoomShoppingListProps {
  readonly params: Promise<{ readonly projectId: string; readonly roomId: string }>;
}

export default async function RoomShoppingListPage({ params }: RoomShoppingListProps) {
  const { projectId, roomId } = await params;
  if (!isValidUuid(projectId) || !isValidUuid(roomId)) notFound();
  await requireUser({ nextPath: `/projects/${projectId}/rooms/${roomId}/shopping-list` });
  const backendConfigured = Boolean(process.env.RUUMIVO_API_BASE_URL?.trim());
  return (
    <ShoppingListWorkspace
      backendConfigured={backendConfigured}
      projectId={projectId}
      roomId={roomId}
    />
  );
}
