import type { Metadata } from "next";
import { DesignerErrorState } from "@/components/designer/designer-error-state";
import { DesignerWorkspace } from "@/components/designer/designer-workspace";
import { getDesignerPageData } from "@/lib/designer/data";

export const dynamic = "force-dynamic";

export const metadata: Metadata = {
  title: "AI Room Designer — Ruumivo",
  robots: {
    index: false,
    follow: false,
  },
};

export interface RoomDesignerPageProps {
  readonly params: Promise<{
    readonly projectId: string;
    readonly roomId: string;
  }>;
}

/**
 * Protected AI Room Designer workspace enforcing server-side authentication,
 * RLS-verified project ownership, and room membership before rendering user data.
 */
export default async function RoomDesignerPage({
  params,
}: RoomDesignerPageProps) {
  const { projectId, roomId } = await params;
  const result = await getDesignerPageData(projectId, roomId);

  if (result.status === "not_found") {
    return (
      <DesignerErrorState
        title="Room Workspace Not Found"
        message={result.message}
      />
    );
  }

  if (result.status === "error") {
    return (
      <DesignerErrorState
        title="Unable to Load Room Workspace"
        message={result.message}
      />
    );
  }

  return <DesignerWorkspace data={result.data} />;
}
