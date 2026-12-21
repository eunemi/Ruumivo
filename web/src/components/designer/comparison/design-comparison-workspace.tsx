"use client";

import Link from "next/link";
import { useMemo, useRef, useState } from "react";
import { FormError } from "@/components/auth/form-error";
import { FormStatus } from "@/components/auth/form-status";
import { PrivateBeforeAfterSlider } from "@/components/designer/comparison/before-after-slider";
import { ComparisonErrorState } from "@/components/designer/comparison/comparison-error-state";
import { ComparisonLoadingState } from "@/components/designer/comparison/comparison-loading-state";
import { ComparisonModeSelector } from "@/components/designer/comparison/comparison-mode-selector";
import { DesignMetadataPanel } from "@/components/designer/comparison/design-metadata-panel";
import { ExpandedComparisonDialog } from "@/components/designer/comparison/expanded-comparison-dialog";
import { GeometryValidationSummary } from "@/components/designer/comparison/geometry-validation-summary";
import { SideBySideComparison } from "@/components/designer/comparison/side-by-side-comparison";
import { SingleImageView } from "@/components/designer/comparison/single-image-view";
import { useComparisonPosition } from "@/components/designer/comparison/use-comparison-position";
import {
  usePrivateComparisonImages,
  type UsePrivateComparisonImagesResult,
} from "@/components/designer/comparison/use-private-comparison-images";
import { Button, Card, buttonVariants } from "@/components/ui";
import {
  evaluateImageAlignment,
  resolveEffectiveComparisonMode,
  SOURCE_UNAVAILABLE_MESSAGES,
} from "@/lib/designer/comparison";
import type { ComparisonMode } from "@/types/comparison";

export interface DesignComparisonWorkspaceProps {
  readonly projectId: string;
  readonly roomId: string;
  readonly roomName: string;
  readonly designId: string;
  readonly showStandaloneLink?: boolean;
  readonly onSessionExpired: () => void;
}

export interface DesignComparisonWorkspaceInnerProps {
  readonly projectId: string;
  readonly roomId: string;
  readonly roomName: string;
  readonly designId: string;
  readonly showStandaloneLink?: boolean;
  readonly dataState: UsePrivateComparisonImagesResult;
}

/**
 * Full Before & After Comparison Engine uniting exact immutable source revision matching,
 * interactive slider, side-by-side view, individual image views, expanded viewing dialog,
 * safe signed URL refresh recovery, metadata summary, and geometry findings.
 */
export function DesignComparisonWorkspace(props: DesignComparisonWorkspaceProps) {
  const dataState = usePrivateComparisonImages({
    projectId: props.projectId,
    roomId: props.roomId,
    designId: props.designId,
    onSessionExpired: props.onSessionExpired,
  });

  return (
    <DesignComparisonWorkspaceInner
      projectId={props.projectId}
      roomId={props.roomId}
      roomName={props.roomName}
      designId={props.designId}
      showStandaloneLink={props.showStandaloneLink}
      dataState={dataState}
    />
  );
}

/**
 * Shared state-injected variant allowing DesignDetailClient to avoid duplicate private image fetches.
 */
export function DesignComparisonWorkspaceInner({
  projectId,
  roomId,
  roomName,
  designId,
  showStandaloneLink = false,
  dataState,
}: DesignComparisonWorkspaceInnerProps) {
  const [requestedMode, setRequestedMode] = useState<ComparisonMode>("slider");
  const [isExpanded, setIsExpanded] = useState(false);
  const expandTriggerRef = useRef<HTMLButtonElement>(null);

  const sliderController = useComparisonPosition(50);

  const alignment = useMemo(() => {
    if (!dataState.comparison) {
      return null;
    }
    const { source_image: src, design, geometry } = dataState.comparison;
    return evaluateImageAlignment({
      originalWidth: src.width,
      originalHeight: src.height,
      generatedWidth: design.width,
      generatedHeight: design.height,
      backendAspectRatioCompatible: geometry.aspect_ratio_compatible,
      backendOrientationConsistent: geometry.orientation_consistent,
      suspectedCropping: geometry.suspected_cropping,
      suspectedStretching: geometry.suspected_stretching,
    });
  }, [dataState.comparison]);

  if (dataState.isLoading) {
    return <ComparisonLoadingState />;
  }

  if (dataState.error || !dataState.comparison) {
    return (
      <ComparisonErrorState
        message={
          dataState.error?.message ??
          "Could not load the design comparison right now."
        }
        recoverable={Boolean(dataState.error?.recoverable)}
        onRetry={dataState.reloadComparison}
      />
    );
  }

  const { comparison, sourceUrl, generatedUrl } = dataState;
  const { design, source_image: sourceImage, geometry } = comparison;

  const sourceAvailable =
    sourceImage.availability === "available" && Boolean(sourceUrl);
  const overlaySupported = Boolean(alignment?.overlaySupported);
  const activeMode = resolveEffectiveComparisonMode({
    requestedMode,
    sourceAvailable,
    overlaySupported,
  });

  const sourceVersionLabel = sourceImage.version_number
    ? `Revision ${sourceImage.version_number}`
    : `Revision ${sourceImage.version_id.slice(0, 8)}…`;
  const sourceDimensions =
    sourceImage.width && sourceImage.height
      ? `${sourceImage.width} × ${sourceImage.height} px`
      : null;
  const generatedDimensions = `${design.width} × ${design.height} px`;

  const sourceUnavailableMessage =
    SOURCE_UNAVAILABLE_MESSAGES[sourceImage.unavailable_reason ?? ""] ??
    "The original source photograph revision for this design is no longer available. Ruumivo never substitutes a different photograph.";

  const beforeAlt = `Original room photograph (${sourceVersionLabel}) for ${roomName}`;
  const afterAlt = `AI-generated ${design.interior_style ?? "interior"} design concept for ${roomName}`;

  const renderViewport = () => {
    if (!generatedUrl) {
      return (
        <div className="space-y-3 rounded-2xl border border-border bg-secondary/35 p-6 text-center">
          <p className="type-body-sm text-muted-foreground">
            {dataState.generatedLoadError ??
              "Generated design image preview is temporarily unavailable."}
          </p>
          <Button
            variant="outline"
            size="sm"
            disabled={dataState.isRefreshingGenerated}
            onClick={dataState.refreshGeneratedUrlManual}
          >
            {dataState.isRefreshingGenerated
              ? "Refreshing..."
              : "Refresh Design Image Link"}
          </Button>
        </div>
      );
    }

    if (activeMode === "slider" && sourceUrl && alignment) {
      return (
        <PrivateBeforeAfterSlider
          beforeSrc={sourceUrl}
          afterSrc={generatedUrl}
          beforeAlt={beforeAlt}
          afterAlt={afterAlt}
          containerAspectRatio={alignment.containerAspectRatio}
          controller={sliderController}
          onBeforeError={dataState.handleSourceImageError}
          onAfterError={dataState.handleGeneratedImageError}
        />
      );
    }

    if (activeMode === "side_by_side" && sourceUrl) {
      return (
        <SideBySideComparison
          beforeSrc={sourceUrl}
          afterSrc={generatedUrl}
          beforeAlt={beforeAlt}
          afterAlt={afterAlt}
          sourceDimensions={sourceDimensions}
          generatedDimensions={generatedDimensions}
          sourceVersionLabel={sourceVersionLabel}
          alignmentReason={alignment && !alignment.overlaySupported ? alignment.reason : null}
          onBeforeError={dataState.handleSourceImageError}
          onAfterError={dataState.handleGeneratedImageError}
        />
      );
    }

    if (activeMode === "original" && sourceUrl) {
      return (
        <SingleImageView
          src={sourceUrl}
          alt={beforeAlt}
          badgeLabel="Original Room Photograph"
          badgeVariant="neutral"
          caption={`${sourceVersionLabel}${sourceDimensions ? ` · ${sourceDimensions}` : ""}`}
          onError={dataState.handleSourceImageError}
        />
      );
    }

    return (
      <SingleImageView
        src={generatedUrl}
        alt={afterAlt}
        badgeLabel="Generated Interior Design"
        badgeVariant="primary"
        caption={`${design.interior_style ?? "Recorded style"} · ${generatedDimensions}`}
        onError={dataState.handleGeneratedImageError}
      />
    );
  };

  return (
    <Card padding="md" elevation="sm" className="space-y-5 bg-surface">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-start">
        <div className="space-y-1">
          <h2 className="type-h3 text-foreground">
            Before &amp; After Comparison
          </h2>
          <p className="type-caption text-muted-foreground">
            Comparing against exact immutable source {sourceVersionLabel} for{" "}
            {roomName}.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {showStandaloneLink ? (
            <Link
              href={`/projects/${projectId}/rooms/${roomId}/designs/${designId}`}
              className={buttonVariants({ variant: "ghost", size: "sm" })}
            >
              Open Design Page
            </Link>
          ) : null}

          <button
            ref={expandTriggerRef}
            type="button"
            onClick={() => setIsExpanded(true)}
            className={buttonVariants({ variant: "outline", size: "sm" })}
          >
            Expand View
          </button>
        </div>
      </div>

      {design.is_simulated ? (
        <FormStatus
          tone="warning"
          title="Development test output"
          message="This concept was generated by the deterministic non-billable test adapter rather than a live external AI model."
        />
      ) : null}

      {sourceImage.availability === "unavailable" ? (
        <FormStatus
          tone="warning"
          title="Original source photograph unavailable"
          message={sourceUnavailableMessage}
        />
      ) : dataState.sourceLoadError ? (
        <div className="flex flex-col gap-2">
          <FormError message={dataState.sourceLoadError} />
          <div>
            <Button
              variant="outline"
              size="sm"
              disabled={dataState.isRefreshingSource}
              onClick={dataState.refreshSourceUrlManual}
            >
              {dataState.isRefreshingSource
                ? "Refreshing..."
                : "Refresh Original Photo Link"}
            </Button>
          </div>
        </div>
      ) : null}

      <ComparisonModeSelector
        activeMode={activeMode}
        sourceAvailable={sourceAvailable}
        overlaySupported={overlaySupported}
        onChangeMode={setRequestedMode}
      />

      {/* Unmount inline slider while expanded dialog renders to prevent duplicate range IDs/refs */}
      {!isExpanded ? (
        renderViewport()
      ) : (
        <div className="flex aspect-[4/3] w-full items-center justify-center rounded-2xl border border-border bg-secondary/40 p-6 text-center">
          <p className="type-body-sm text-muted-foreground">
            Comparison opened in expanded view.
          </p>
        </div>
      )}

      <div className="grid gap-4 lg:grid-cols-12">
        <div className="lg:col-span-5">
          <DesignMetadataPanel roomName={roomName} comparison={comparison} />
        </div>
        <div className="lg:col-span-7">
          <GeometryValidationSummary geometry={geometry} />
        </div>
      </div>

      <ExpandedComparisonDialog
        open={isExpanded}
        title={`${roomName} — Before & After`}
        activeMode={activeMode}
        sourceAvailable={sourceAvailable}
        overlaySupported={overlaySupported}
        returnFocusRef={expandTriggerRef}
        onChangeMode={setRequestedMode}
        onClose={() => setIsExpanded(false)}
      >
        {renderViewport()}
      </ExpandedComparisonDialog>
    </Card>
  );
}
