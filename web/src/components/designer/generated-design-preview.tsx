"use client";

import { DesignComparisonWorkspace } from "@/components/designer/comparison/design-comparison-workspace";

export interface GeneratedDesignPreviewProps {
  readonly projectId: string;
  readonly roomId: string;
  readonly roomName: string;
  readonly designId: string;
  readonly onSessionExpired: () => void;
}

/**
 * Integrates the full Before & After Comparison Engine directly into the AI Room Designer
 * result section while linking to the standalone authorized design detail route.
 */
export function GeneratedDesignPreview({
  projectId,
  roomId,
  roomName,
  designId,
  onSessionExpired,
}: GeneratedDesignPreviewProps) {
  return (
    <DesignComparisonWorkspace
      projectId={projectId}
      roomId={roomId}
      roomName={roomName}
      designId={designId}
      showStandaloneLink
      onSessionExpired={onSessionExpired}
    />
  );
}
