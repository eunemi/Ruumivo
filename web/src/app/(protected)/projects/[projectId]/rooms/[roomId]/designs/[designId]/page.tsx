import type { Metadata } from "next";
import { DesignDetailClient } from "@/components/designer/comparison/design-detail-client";
import { DesignerErrorState } from "@/components/designer/designer-error-state";
import { getDesignComparisonPageData } from "@/lib/designer/data";

export const dynamic = "force-dynamic";

export const metadata: Metadata = {
  title: "Design Comparison — Ruumivo",
  robots: {
    index: false,
    follow: false,
  },
};

export interface DesignComparisonPageProps {
  readonly params: Promise<{
    readonly projectId: string;
    readonly roomId: string;
    readonly designId: string;
  }>;
}

/**
 * Protected standalone Before & After comparison page enforcing server-side authentication,
 * project ownership, and room membership before rendering private comparison controls.
 */
export default async function DesignComparisonPage({
  params,
}: DesignComparisonPageProps) {
  const { projectId, roomId, designId } = await params;
  const result = await getDesignComparisonPageData(projectId, roomId, designId);

  if (result.status === "not_found") {
    return (
      <DesignerErrorState
        eyebrow="DESIGN COMPARISON"
        title="Design Comparison Not Found"
        message={result.message}
      />
    );
  }

  if (result.status === "error") {
    return (
      <DesignerErrorState
        eyebrow="DESIGN COMPARISON"
        title="Unable to Load Comparison"
        message={result.message}
      />
    );
  }

  return <DesignDetailClient data={result.data} />;
}
