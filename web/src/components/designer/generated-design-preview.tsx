"use client";

import { useEffect, useRef, useState } from "react";
import { FormError } from "@/components/auth/form-error";
import { FormStatus } from "@/components/auth/form-status";
import { Badge, Button, Card } from "@/components/ui";
import {
  DesignerApiClientError,
  getDesignDetail,
  getDesignImageUrl,
} from "@/lib/designer/api-client";
import { getGeometryStatusPresentation } from "@/lib/designer/status-presentation";
import { isSafePrivateImageUrl } from "@/lib/designer/validation";
import type { GeneratedDesignDetailResponse } from "@/types/designer";

export interface GeneratedDesignPreviewProps {
  readonly projectId: string;
  readonly roomId: string;
  readonly roomName: string;
  readonly designId: string;
  readonly onSessionExpired: () => void;
}

function formatDateLabel(isoDate: string): string {
  const parsed = new Date(isoDate);
  if (Number.isNaN(parsed.getTime())) {
    return isoDate;
  }
  return new Intl.DateTimeFormat("en-IN", {
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  }).format(parsed);
}

/**
 * Displays a verified, publishable (`available`) generated design retrieved through
 * short-lived private signed URLs. Never renders rejected/unavailable outputs or mock imagery.
 */
export function GeneratedDesignPreview({
  projectId,
  roomId,
  roomName,
  designId,
  onSessionExpired,
}: GeneratedDesignPreviewProps) {
  const refreshTriedRef = useRef(false);

  const [detail, setDetail] = useState<GeneratedDesignDetailResponse | null>(
    null,
  );
  const [signedUrl, setSignedUrl] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  useEffect(() => {
    refreshTriedRef.current = false;
    const controller = new AbortController();

    const load = async () => {
      setIsLoading(true);
      setErrorMessage(null);
      setSignedUrl(null);
      setDetail(null);

      try {
        const [detailRes, imgRes] = await Promise.all([
          getDesignDetail({
            projectId,
            roomId,
            designId,
            signal: controller.signal,
          }),
          getDesignImageUrl({
            projectId,
            roomId,
            designId,
            signal: controller.signal,
          }),
        ]);

        if (controller.signal.aborted) {
          return;
        }

        if (detailRes.availability_status !== "available") {
          setDetail(detailRes);
          setSignedUrl(null);
          setErrorMessage(
            "This generated design is not currently available for preview.",
          );
          return;
        }

        setDetail(detailRes);
        if (isSafePrivateImageUrl(imgRes.signed_url)) {
          setSignedUrl(imgRes.signed_url);
        } else {
          setErrorMessage("Received an invalid signed image link.");
        }
      } catch (error) {
        if (error instanceof DOMException && error.name === "AbortError") {
          return;
        }
        if (error instanceof DesignerApiClientError) {
          if (error.details.status === 401) {
            setSignedUrl(null);
            onSessionExpired();
            return;
          }
          if (error.details.status === 404) {
            setErrorMessage(
              "This generated design was deleted, rejected, or is no longer accessible.",
            );
            return;
          }
          setErrorMessage(error.details.message);
        } else {
          setErrorMessage("Unable to load this generated design right now.");
        }
      } finally {
        if (!controller.signal.aborted) {
          setIsLoading(false);
        }
      }
    };

    void load();
    return () => controller.abort();
  }, [designId, onSessionExpired, projectId, roomId]);

  const handleRefreshSignedUrl = async () => {
    setErrorMessage(null);
    setIsLoading(true);
    try {
      const imgRes = await getDesignImageUrl({ projectId, roomId, designId });
      if (isSafePrivateImageUrl(imgRes.signed_url)) {
        setSignedUrl(imgRes.signed_url);
      } else {
        setErrorMessage("Received an invalid signed image link.");
      }
    } catch (error) {
      if (
        error instanceof DesignerApiClientError &&
        error.details.status === 401
      ) {
        setSignedUrl(null);
        onSessionExpired();
        return;
      }
      setErrorMessage("Could not refresh the private design image link.");
    } finally {
      setIsLoading(false);
    }
  };

  const handleImageError = () => {
    if (!refreshTriedRef.current) {
      refreshTriedRef.current = true;
      void handleRefreshSignedUrl();
      return;
    }
    setSignedUrl(null);
    setErrorMessage(
      "The private signed image link expired or failed to load. Refresh the link to try again.",
    );
  };

  const geomMeta = getGeometryStatusPresentation(
    detail?.geometry_validation_status,
  );

  return (
    <Card padding="md" elevation="sm" className="space-y-4 bg-surface">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="type-h3 text-foreground">Generated Design Preview</h2>
            {geomMeta ? (
              <Badge variant={geomMeta.variant}>
                Geometry: {geomMeta.label}
              </Badge>
            ) : null}
            {detail?.is_simulated ? (
              <Badge variant="warning">Simulated Test Output</Badge>
            ) : null}
          </div>
          <p className="type-caption text-muted-foreground">
            Private AI-generated visual concept for {roomName}
            {detail?.interior_style ? ` · ${detail.interior_style}` : ""}
          </p>
        </div>

        <Button
          variant="ghost"
          size="sm"
          disabled={isLoading}
          onClick={() => {
            refreshTriedRef.current = false;
            void handleRefreshSignedUrl();
          }}
        >
          Refresh Image Link
        </Button>
      </div>

      {detail?.is_simulated ? (
        <FormStatus
          tone="warning"
          title="Development test output"
          message="This image was produced by the non-billable deterministic test adapter, not a live external AI model."
        />
      ) : null}

      <div className="relative aspect-[4/3] w-full overflow-hidden rounded-xl border border-border bg-secondary/45">
        {signedUrl ? (
          // Native <img> avoids routing short-lived private bearer URLs through /_next/image shared cache.
          // eslint-disable-next-line @next/next/no-img-element
          <img
            src={signedUrl}
            alt={`AI-generated ${detail?.interior_style ?? "interior"} design concept for ${roomName}`}
            referrerPolicy="no-referrer"
            decoding="async"
            onError={handleImageError}
            className="h-full w-full object-cover"
          />
        ) : isLoading ? (
          <div
            aria-busy="true"
            className="flex h-full w-full items-center justify-center p-6 text-center"
          >
            <p className="type-body-sm text-muted-foreground">
              Retrieving private design image...
            </p>
          </div>
        ) : (
          <div className="flex h-full w-full items-center justify-center p-6 text-center">
            <p className="type-body-sm text-muted-foreground">
              Preview unavailable.
            </p>
          </div>
        )}
      </div>

      {errorMessage ? <FormError message={errorMessage} /> : null}

      {geomMeta ? (
        <p className="type-caption rounded-lg border border-border bg-background px-3.5 py-2.5 text-muted-foreground">
          <strong className="font-medium text-foreground">
            Structural check ({geomMeta.label}):
          </strong>{" "}
          {geomMeta.description}
        </p>
      ) : null}

      {detail ? (
        <dl className="grid gap-3 border-t border-border pt-4 text-xs sm:grid-cols-2 lg:grid-cols-4">
          <div>
            <dt className="text-muted-foreground">Style</dt>
            <dd className="mt-0.5 font-medium text-foreground">
              {detail.interior_style ?? "Recorded style"}
            </dd>
          </div>
          <div>
            <dt className="text-muted-foreground">Created</dt>
            <dd className="mt-0.5 font-medium text-foreground tabular-nums">
              {formatDateLabel(detail.created_at)}
            </dd>
          </div>
          <div>
            <dt className="text-muted-foreground">Resolution</dt>
            <dd className="mt-0.5 font-medium text-foreground tabular-nums">
              {detail.width} × {detail.height} px
            </dd>
          </div>
          <div>
            <dt className="text-muted-foreground">Source Photo Revision</dt>
            <dd className="mt-0.5 truncate font-mono text-[11px] font-medium text-foreground">
              {detail.source_image_version_id.slice(0, 8)}…
            </dd>
          </div>
        </dl>
      ) : null}
    </Card>
  );
}
