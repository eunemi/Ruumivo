"use client";

import Link from "next/link";
import { useState } from "react";
import { FormError } from "@/components/auth/form-error";
import { FormStatus } from "@/components/auth/form-status";
import { DesignComparisonWorkspace } from "@/components/designer/comparison/design-comparison-workspace";
import { Badge } from "@/components/ui";
import type { DesignComparisonPageData } from "@/types/comparison";

export interface DesignDetailClientProps {
  readonly data: DesignComparisonPageData;
}

/**
 * Standalone authorized design comparison page shell reusing DesignComparisonWorkspace.
 */
export function DesignDetailClient({ data }: DesignDetailClientProps) {
  const [sessionExpired, setSessionExpired] = useState(false);

  return (
    <div className="space-y-6">
      <header className="space-y-3 border-b border-border pb-5">
        <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
          <Link
            href={`/projects/${data.projectId}/rooms/${data.roomId}/designer`}
            className="rounded-sm font-medium text-primary underline-offset-4 transition-colors hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
          >
            ← Back to Room Designer
          </Link>
          <span aria-hidden="true">·</span>
          <Link
            href="/designer"
            className="rounded-sm transition-colors hover:text-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
          >
            All Designer Rooms
          </Link>
        </div>

        <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-end">
          <div className="space-y-1">
            <p className="type-label text-primary">{data.projectTitle}</p>
            <h1 className="type-h1 text-foreground">
              {data.roomName} Comparison
            </h1>
          </div>

          <Badge
            variant={data.projectStatus === "archived" ? "warning" : "success"}
          >
            {data.projectStatus === "archived"
              ? "Archived · Read-Only"
              : data.projectStatus === "draft"
                ? "Draft Project"
                : "Active Project"}
          </Badge>
        </div>
      </header>

      {!data.backendConfigured ? (
        <FormStatus
          tone="warning"
          title="Generation backend not configured"
          message="RUUMIVO_API_BASE_URL is not configured in this environment. Private comparison images and revision metadata cannot be retrieved until the backend is connected."
        />
      ) : sessionExpired ? (
        <FormError
          title="Session expired"
          message="Your session expired and private comparison images were cleared. Refresh this page or sign in again."
        />
      ) : (
        <DesignComparisonWorkspace
          projectId={data.projectId}
          roomId={data.roomId}
          roomName={data.roomName}
          designId={data.designId}
          onSessionExpired={() => setSessionExpired(true)}
        />
      )}
    </div>
  );
}
