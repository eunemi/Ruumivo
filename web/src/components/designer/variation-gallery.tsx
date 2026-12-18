"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { Badge, Button, Card, buttonVariants } from "@/components/ui";
import { DesignerApiClientError, getDesignImageUrl } from "@/lib/designer/api-client";
import {
  DESIGN_AVAILABILITY_META,
  getGeometryStatusPresentation,
  VARIATION_EXECUTION_STATUS_META,
} from "@/lib/designer/status-presentation";
import { isSafePrivateImageUrl } from "@/lib/designer/validation";
import { cn } from "@/lib/cn";
import type { VariationSummaryItem } from "@/types/designer";

export interface VariationGalleryProps {
  readonly projectId: string;
  readonly roomId: string;
  readonly roomName: string;
  readonly variations: ReadonlyArray<VariationSummaryItem>;
  readonly selectedDesignId: string | null;
  readonly onSelectPreferredDesign: (designId: string) => void;
  readonly onSessionExpired: () => void;
}

/**
 * Responsive gallery displaying individual variations inside a generation group.
 * Fetches private signed URLs strictly for `available` variations via native <img>
 * (never routed through /_next/image). Preferred selection is workspace-scoped only.
 */
export function VariationGallery({
  projectId,
  roomId,
  roomName,
  variations,
  selectedDesignId,
  onSelectPreferredDesign,
  onSessionExpired,
}: VariationGalleryProps) {
  const [imageUrls, setImageUrls] = useState<Readonly<Record<string, string>>>({});
  const [imageErrors, setImageErrors] = useState<Readonly<Record<string, string>>>({});
  const fetchedRef = useRef<Set<string>>(new Set());
  const onExpiredRef = useRef(onSessionExpired);

  useEffect(() => {
    onExpiredRef.current = onSessionExpired;
  }, [onSessionExpired]);

  useEffect(() => {
    const controller = new AbortController();
    const toFetch = variations.filter(
      (v) =>
        v.design_availability === "available" &&
        v.design_id !== null &&
        !fetchedRef.current.has(v.design_id),
    );
    if (toFetch.length === 0) {
      return () => controller.abort();
    }

    for (const v of toFetch) {
      const designId = v.design_id as string;
      fetchedRef.current.add(designId);
      void (async () => {
        try {
          const res = await getDesignImageUrl({
            projectId,
            roomId,
            designId,
            signal: controller.signal,
          });
          if (controller.signal.aborted) {
            return;
          }
          if (isSafePrivateImageUrl(res.signed_url)) {
            setImageUrls((prev) => ({ ...prev, [designId]: res.signed_url }));
          } else {
            setImageErrors((prev) => ({
              ...prev,
              [designId]: "Invalid private image URL received.",
            }));
          }
        } catch (err) {
          if (controller.signal.aborted) {
            return;
          }
          if (
            err instanceof DesignerApiClientError &&
            err.details.status === 401
          ) {
            onExpiredRef.current();
            return;
          }
          setImageErrors((prev) => ({
            ...prev,
            [designId]: "Preview link could not be loaded right now.",
          }));
        }
      })();
    }

    return () => {
      controller.abort();
    };
  }, [projectId, roomId, variations]);

  if (variations.length === 0) {
    return null;
  }

  return (
    <Card padding="md" elevation="sm" className="space-y-4 bg-surface">
      <div className="flex flex-col justify-between gap-2 sm:flex-row sm:items-end">
        <div className="space-y-0.5">
          <h2 className="type-h3 text-foreground">Design Variations Gallery</h2>
          <p className="type-caption text-muted-foreground">
            Each variation is validated independently against the original room photograph. Preferred selection applies only to this workspace view (permanent saving is not enabled yet).
          </p>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        {variations.map((v) => {
          const execMeta =
            VARIATION_EXECUTION_STATUS_META[v.execution_status] ?? {
              label: "Queued",
              variant: "neutral" as const,
            };
          const availMeta = DESIGN_AVAILABILITY_META[v.design_availability];
          const geomMeta = getGeometryStatusPresentation(
            v.geometry_validation_status,
          );
          const isAvailable =
            v.design_availability === "available" && v.design_id !== null;
          const designId = v.design_id;
          const isSelected = Boolean(designId && designId === selectedDesignId);
          const imgSrc = designId ? imageUrls[designId] : undefined;
          const imgErr = designId ? imageErrors[designId] : undefined;

          return (
            <article
              key={v.variation_id}
              aria-label={`Variation ${v.variation_index + 1}${v.interior_style ? `, ${v.interior_style}` : ""}`}
              className={cn(
                "flex flex-col gap-3 rounded-2xl border bg-background p-3.5 transition-colors",
                isSelected ? "border-primary ring-1 ring-primary" : "border-border",
              )}
            >
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="space-y-0.5">
                  <p className="font-sans text-xs font-semibold uppercase tracking-[0.06em] text-muted-foreground">
                    Variation {v.variation_index + 1}
                    {v.variation_label ? ` · ${v.variation_label}` : ""}
                  </p>
                  <h3 className="type-h4 text-foreground">
                    {v.interior_style ?? "Selected Style"}
                  </h3>
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {isSelected ? (
                    <Badge variant="primary">Selected</Badge>
                  ) : null}
                  <Badge variant={execMeta.variant}>{execMeta.label}</Badge>
                </div>
              </div>

              <div className="relative aspect-[4/3] w-full overflow-hidden rounded-xl border border-border bg-secondary/45">
                {isAvailable && imgSrc ? (
                  /* eslint-disable-next-line @next/next/no-img-element */
                  <img
                    src={imgSrc}
                    alt={`Variation ${v.variation_index + 1}: ${v.interior_style ?? "interior"} design concept for ${roomName}`}
                    referrerPolicy="no-referrer"
                    decoding="async"
                    className="h-full w-full object-contain"
                  />
                ) : isAvailable && imgErr ? (
                  <div className="flex h-full items-center justify-center p-4 text-center text-xs text-muted-foreground">
                    {imgErr}
                  </div>
                ) : v.execution_status === "running" ||
                  v.execution_status === "queued" ? (
                  <div className="flex h-full flex-col items-center justify-center gap-2 p-4">
                    <div
                      aria-hidden="true"
                      className="h-24 w-full animate-pulse rounded-lg bg-secondary"
                    />
                    <span className="type-caption text-muted-foreground">
                      {v.execution_status === "running"
                        ? "Processing variation…"
                        : "Waiting in queue…"}
                    </span>
                  </div>
                ) : v.design_availability === "review_required" ? (
                  <div className="flex h-full items-center justify-center p-4 text-center text-xs text-warning-foreground">
                    Held privately for review — architectural consistency could not be verified confidently.
                  </div>
                ) : v.design_availability === "rejected" ? (
                  <div className="flex h-full items-center justify-center p-4 text-center text-xs text-error">
                    Rejected by technical or architectural preservation checks.
                  </div>
                ) : (
                  <div className="flex h-full items-center justify-center p-4 text-center text-xs text-muted-foreground">
                    {v.user_safe_error?.message ?? "No generated design available for this variation."}
                  </div>
                )}
              </div>

              <div className="flex flex-wrap items-center gap-1.5 text-xs">
                <Badge variant={availMeta.variant}>
                  {availMeta.label}
                </Badge>
                {geomMeta ? (
                  <Badge variant={geomMeta.variant}>
                    Geometry: {geomMeta.label}
                  </Badge>
                ) : null}
                {v.outcome_uncertain ? (
                  <Badge variant="warning">Reconciliation Required</Badge>
                ) : null}
              </div>

              {isAvailable && designId ? (
                <div className="mt-auto flex flex-wrap gap-2 pt-1">
                  <Button
                    variant={isSelected ? "secondary" : "primary"}
                    size="sm"
                    onClick={() => onSelectPreferredDesign(designId)}
                  >
                    {isSelected ? "Preferred in View" : "Select Preferred"}
                  </Button>
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => onSelectPreferredDesign(designId)}
                  >
                    View Design
                  </Button>
                  <Link
                    href={`/projects/${projectId}/rooms/${roomId}/designs/${designId}`}
                    className={buttonVariants({ variant: "ghost", size: "sm" })}
                  >
                    Compare with Original
                  </Link>
                </div>
              ) : null}
            </article>
          );
        })}
      </div>
    </Card>
  );
}
