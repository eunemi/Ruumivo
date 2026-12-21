"use client";

import Link from "next/link";
import { useState } from "react";
import { FormError } from "@/components/auth/form-error";
import { FormStatus } from "@/components/auth/form-status";
import { DesignComparisonWorkspaceInner } from "@/components/designer/comparison/design-comparison-workspace";
import { usePrivateComparisonImages } from "@/components/designer/comparison/use-private-comparison-images";
import { ShopYourDesignSection } from "@/components/designer/shop/shop-your-design-section";
import { Badge, buttonVariants } from "@/components/ui";
import type { DesignComparisonPageData } from "@/types/comparison";

export interface DesignDetailClientProps {
  readonly data: DesignComparisonPageData;
}

function AuthorizedDesignWorkspace({ data }: DesignDetailClientProps) {
  const [sessionExpired, setSessionExpired] = useState(false);
  const dataState = usePrivateComparisonImages({
    projectId: data.projectId,
    roomId: data.roomId,
    designId: data.designId,
    onSessionExpired: () => setSessionExpired(true),
  });

  if (sessionExpired) {
    return (
      <FormError
        title="Session expired"
        message="Your session expired and private comparison images were cleared. Refresh this page or sign in again."
      />
    );
  }

  const generatedAlt = `AI-generated ${dataState.comparison?.design.interior_style ?? "interior"} design concept for ${data.roomName}`;

  return (
    <>
      <DesignComparisonWorkspaceInner
        projectId={data.projectId}
        roomId={data.roomId}
        roomName={data.roomName}
        designId={data.designId}
        dataState={dataState}
      />
      <ShopYourDesignSection
        designId={data.designId}
        generatedImageUrl={dataState.generatedUrl}
        generatedImageAlt={generatedAlt}
        generatedWidth={dataState.comparison?.design.width ?? null}
        generatedHeight={dataState.comparison?.design.height ?? null}
        generatedLoadError={dataState.generatedLoadError}
        isRefreshingGenerated={dataState.isRefreshingGenerated}
        onGeneratedImageError={dataState.handleGeneratedImageError}
        onRefreshGeneratedImage={dataState.refreshGeneratedUrlManual}
        onSessionExpired={() => setSessionExpired(true)}
      />
    </>
  );
}

/**
 * Standalone authorized design comparison & Shop Your Design page shell.
 * Shares a single `usePrivateComparisonImages` hook result to avoid duplicate signed URL requests.
 */
export function DesignDetailClient({ data }: DesignDetailClientProps) {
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

          <div className="flex flex-wrap items-center gap-2">
            <Link
              href={`/projects/${data.projectId}/rooms/${data.roomId}/designs/${data.designId}/customize`}
              className={buttonVariants({
                variant: "outline",
                size: "sm",
                className: "rounded-[4px]",
              })}
            >
              Customize Design
            </Link>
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
        </div>
      </header>

      {!data.backendConfigured ? (
        <FormStatus
          tone="warning"
          title="Generation backend not configured"
          message="RUUMIVO_API_BASE_URL is not configured in this environment. Private comparison images and revision metadata cannot be retrieved until the backend is connected."
        />
      ) : (
        <AuthorizedDesignWorkspace data={data} />
      )}
    </div>
  );
}
