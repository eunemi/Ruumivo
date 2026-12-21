import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { RoomBudgetPlanner } from "@/components/budget/room-budget-planner";
import { isValidUuid } from "@/lib/designer/validation";
import { requireUser } from "@/lib/supabase/guards";

export const dynamic = "force-dynamic";

export const metadata: Metadata = {
  title: "Room Budget Planner | Ruumivo",
  robots: { index: false, follow: false },
};

interface BudgetPageProps {
  readonly params: Promise<{ readonly projectId: string; readonly roomId: string }>;
}

export default async function RoomBudgetPage({ params }: BudgetPageProps) {
  const { projectId, roomId } = await params;
  if (!isValidUuid(projectId) || !isValidUuid(roomId)) {
    notFound();
  }
  await requireUser({
    nextPath: `/projects/${projectId}/rooms/${roomId}/budget`,
  });
  const backendConfigured = Boolean(process.env.RUUMIVO_API_BASE_URL?.trim());
  return (
    <RoomBudgetPlanner
      projectId={projectId}
      roomId={roomId}
      backendConfigured={backendConfigured}
    />
  );
}
