import type { Metadata } from "next";
import { CustomizationWorkspace } from "@/components/designer/customization/customization-workspace";
import { DesignerErrorState } from "@/components/designer/designer-error-state";
import { getDesignComparisonPageData } from "@/lib/designer/data";

export const dynamic = "force-dynamic";

export const metadata: Metadata = {
  title: "Customize Design — Ruumivo",
  robots: {
    index: false,
    follow: false,
  },
};

export interface CustomizeDesignPageProps {
  readonly params: Promise<{
    readonly projectId: string;
    readonly roomId: string;
    readonly designId: string;
  }>;
}

/**
 * Protected Room Customization foundation page (PART 14.1).
 * Reuses `getDesignComparisonPageData` for strict auth, project ownership, and room membership.
 */
export default async function CustomizeDesignPage({
  params,
}: CustomizeDesignPageProps) {
  const { projectId, roomId, designId } = await params;
  const result = await getDesignComparisonPageData(projectId, roomId, designId);

  if (result.status === "not_found") {
    return (
      <DesignerErrorState
        eyebrow="ROOM CUSTOMIZATION"
        title="Design Not Found"
        message={result.message}
      />
    );
  }

  if (result.status === "error") {
    return (
      <DesignerErrorState
        eyebrow="ROOM CUSTOMIZATION"
        title="Unable to Load Workspace"
        message={result.message}
      />
    );
  }

  return <CustomizationWorkspace data={result.data} />;
}
