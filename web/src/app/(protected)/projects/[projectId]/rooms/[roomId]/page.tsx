import type { Metadata } from "next";
import { DesignerErrorState } from "@/components/designer/designer-error-state";
import { RoomWorkspace } from "@/components/room-workspace/room-workspace";
import { getRoomWorkspacePageData } from "@/lib/room-workspace/data";

export const dynamic = "force-dynamic";

export const metadata: Metadata = {
  title: "Room Workspace — Ruumivo",
  robots: {
    index: false,
    follow: false,
  },
};

export interface RoomWorkspacePageProps {
  readonly params: Promise<{
    readonly projectId: string;
    readonly roomId: string;
  }>;
}

/**
 * Unified Design-to-Shop Room Workspace enforcing server-side authentication,
 * RLS-verified project ownership, and room membership.
 */
export default async function RoomWorkspacePage({
  params,
}: RoomWorkspacePageProps) {
  const { projectId, roomId } = await params;
  const result = await getRoomWorkspacePageData(projectId, roomId);

  if (result.status === "not_found") {
    return (
      <DesignerErrorState
        eyebrow="ROOM WORKSPACE"
        title="Room Workspace Not Found"
        message={result.message}
      />
    );
  }

  if (result.status === "error") {
    return (
      <DesignerErrorState
        eyebrow="ROOM WORKSPACE"
        title="Unable to Load Room Workspace"
        message={result.message}
      />
    );
  }

  return <RoomWorkspace data={result.data} />;
}
