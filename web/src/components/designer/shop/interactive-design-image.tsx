"use client";

import { useEffect, useRef, useState } from "react";
import { FurnitureHotspotLayer } from "@/components/designer/shop/furniture-hotspot-layer";
import { Badge, Button, buttonVariants } from "@/components/ui";
import type { FurnitureObjectRecommendationItem } from "@/types/furniture-recommendations";

export interface InteractiveDesignImageProps {
  readonly imageUrl: string | null;
  readonly alt: string;
  readonly naturalWidth: number | null;
  readonly naturalHeight: number | null;
  readonly loadError: string | null;
  readonly isRefreshingImage: boolean;
  readonly items: ReadonlyArray<FurnitureObjectRecommendationItem>;
  readonly hotspotsVisible: boolean;
  readonly selectedObjectId: string | null;
  readonly selectedEstimateIds: ReadonlySet<string>;
  readonly onToggleHotspots: () => void;
  readonly onSelectObject: (objectId: string) => void;
  readonly onImageError: () => void;
  readonly onRefreshImage: () => void;
}

const ZOOM_LEVELS = [1, 1.5, 2] as const;

/**
 * Interactive AI-generated room image viewer with exact `object-contain` hotspot projection,
 * toggleable markers, lightweight CSS zoom controls, and an accessible fullscreen/expanded view.
 * Never attaches generated-image hotspots to the original room photograph.
 */
export function InteractiveDesignImage({
  imageUrl,
  alt,
  naturalWidth,
  naturalHeight,
  loadError,
  isRefreshingImage,
  items,
  hotspotsVisible,
  selectedObjectId,
  selectedEstimateIds,
  onToggleHotspots,
  onSelectObject,
  onImageError,
  onRefreshImage,
}: InteractiveDesignImageProps) {
  const inlineStageRef = useRef<HTMLDivElement>(null);
  const modalStageRef = useRef<HTMLDivElement>(null);
  const modalDialogRef = useRef<HTMLDivElement>(null);
  const expandBtnRef = useRef<HTMLButtonElement>(null);
  const modalCloseBtnRef = useRef<HTMLButtonElement>(null);

  const [inlineSize, setInlineSize] = useState({ width: 0, height: 0 });
  const [modalSize, setModalSize] = useState({ width: 0, height: 0 });
  const [detectedNatural, setDetectedNatural] = useState<{
    width: number;
    height: number;
  } | null>(null);
  const [zoom, setZoom] = useState<(typeof ZOOM_LEVELS)[number]>(1);
  const [expanded, setExpanded] = useState(false);

  const effectiveNaturalWidth = detectedNatural?.width ?? naturalWidth ?? 0;
  const effectiveNaturalHeight = detectedNatural?.height ?? naturalHeight ?? 0;
  const hotspotCapableCount = items.filter((i) => i.hotspot !== null).length;

  useEffect(() => {
    const el = inlineStageRef.current;
    if (!el || typeof ResizeObserver === "undefined") {
      return;
    }
    const update = () => {
      const rect = el.getBoundingClientRect();
      setInlineSize({ width: rect.width, height: rect.height });
    };
    update();
    const observer = new ResizeObserver(update);
    observer.observe(el);
    return () => observer.disconnect();
  }, [imageUrl, zoom]);

  useEffect(() => {
    if (!expanded) {
      return;
    }
    const el = modalStageRef.current;
    if (!el || typeof ResizeObserver === "undefined") {
      return;
    }
    const update = () => {
      const rect = el.getBoundingClientRect();
      setModalSize({ width: rect.width, height: rect.height });
    };
    update();
    const observer = new ResizeObserver(update);
    observer.observe(el);
    return () => observer.disconnect();
  }, [expanded, imageUrl, zoom]);

  useEffect(() => {
    if (!expanded) {
      return;
    }
    const trigger = expandBtnRef.current;
    modalCloseBtnRef.current?.focus();
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        if (document.fullscreenElement) {
          void document.exitFullscreen().catch(() => {});
        }
        setExpanded(false);
        queueMicrotask(() => trigger?.focus());
        return;
      }
      if (event.key === "Tab" && modalDialogRef.current) {
        const focusable = Array.from(
          modalDialogRef.current.querySelectorAll<HTMLElement>(
            'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])',
          ),
        );
        if (focusable.length === 0) return;
        const first = focusable[0]!;
        const last = focusable[focusable.length - 1]!;
        if (event.shiftKey && document.activeElement === first) {
          event.preventDefault();
          last.focus();
        } else if (!event.shiftKey && document.activeElement === last) {
          event.preventDefault();
          first.focus();
        }
      }
    };

    window.addEventListener("keydown", handleKeyDown);
    return () => {
      document.body.style.overflow = prevOverflow;
      window.removeEventListener("keydown", handleKeyDown);
    };
  }, [expanded]);

  const handleToggleFullscreen = async () => {
    const node = modalDialogRef.current;
    if (!node || typeof document === "undefined") {
      return;
    }
    try {
      if (document.fullscreenElement) {
        await document.exitFullscreen();
      } else if (node.requestFullscreen) {
        await node.requestFullscreen();
      }
    } catch {
      // Progressive fallback: dialog remains expanded.
    }
  };

  const renderStage = (
    stageRef: React.RefObject<HTMLDivElement | null>,
    size: { width: number; height: number },
    allowOverflowScroll: boolean,
  ) => {
    if (!imageUrl) {
      return (
        <div className="flex aspect-[4/3] w-full flex-col items-center justify-center gap-3 rounded-xl border border-border bg-secondary/40 p-6 text-center">
          <p className="type-body-sm max-w-sm text-muted-foreground">
            {loadError ?? "Generated design image preview is temporarily unavailable."}
          </p>
          <Button
            variant="outline"
            size="sm"
            disabled={isRefreshingImage}
            onClick={onRefreshImage}
            className="rounded-[4px]"
          >
            {isRefreshingImage ? "Refreshing…" : "Refresh Image Link"}
          </Button>
        </div>
      );
    }

    const scaledWidth = `${zoom * 100}%`;
    return (
      <div
        className={`w-full rounded-xl border border-border bg-secondary/50 ${
          allowOverflowScroll ? "max-h-[72vh] overflow-auto" : "overflow-auto"
        }`}
      >
        <div
          ref={stageRef}
          style={{ width: scaledWidth }}
          className="relative aspect-[4/3] min-w-full"
        >
          {/* Private short-lived signed URL rendered directly (never through /_next/image). */}
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src={imageUrl}
            alt={alt}
            onLoad={(event) => {
              const img = event.currentTarget;
              if (img.naturalWidth > 0 && img.naturalHeight > 0) {
                setDetectedNatural({
                  width: img.naturalWidth,
                  height: img.naturalHeight,
                });
              }
            }}
            onError={onImageError}
            className="h-full w-full select-none object-contain"
          />
          <FurnitureHotspotLayer
            items={items}
            containerWidth={size.width}
            containerHeight={size.height}
            naturalWidth={effectiveNaturalWidth}
            naturalHeight={effectiveNaturalHeight}
            visible={hotspotsVisible}
            selectedObjectId={selectedObjectId}
            selectedEstimateIds={selectedEstimateIds}
            onSelectObject={onSelectObject}
          />
        </div>
      </div>
    );
  };

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <Badge variant="neutral">AI-Generated Room</Badge>
          {hotspotCapableCount > 0 ? (
            <Badge variant="accent">
              {hotspotCapableCount} interactive marker
              {hotspotCapableCount === 1 ? "" : "s"}
            </Badge>
          ) : items.length > 0 ? (
            <Badge variant="warning">No reliable markers — use object list</Badge>
          ) : null}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button
            variant="outline"
            size="sm"
            aria-pressed={hotspotsVisible}
            onClick={onToggleHotspots}
            disabled={hotspotCapableCount === 0}
            className="rounded-[4px]"
          >
            {hotspotsVisible ? "Hide Hotspots" : "Show Hotspots"}
          </Button>
          <div
            role="group"
            aria-label="Zoom generated design image"
            className="inline-flex overflow-hidden rounded-[4px] border border-border bg-background"
          >
            {ZOOM_LEVELS.map((level) => (
              <button
                key={level}
                type="button"
                aria-pressed={zoom === level}
                onClick={() => setZoom(level)}
                className={`min-h-9 px-2.5 text-xs font-medium tabular-nums transition-colors focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-ring ${
                  zoom === level
                    ? "bg-primary text-primary-foreground"
                    : "text-foreground hover:bg-secondary"
                }`}
              >
                {level}×
              </button>
            ))}
          </div>
          <button
            ref={expandBtnRef}
            type="button"
            onClick={() => setExpanded(true)}
            disabled={!imageUrl}
            className={buttonVariants({
              variant: "outline",
              size: "sm",
              className: "rounded-[4px]",
            })}
          >
            Expand
          </button>
        </div>
      </div>

      {renderStage(inlineStageRef, inlineSize, false)}

      <p className="type-caption text-muted-foreground">
        Markers indicate approximate regions inside the AI-generated room image
        only — not pixel-perfect object localization or positions on your
        original room photograph.
      </p>

      {expanded ? (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-foreground/65 p-3 backdrop-blur-[2px] sm:p-6"
          onClick={(event) => {
            if (event.target === event.currentTarget) {
              setExpanded(false);
              queueMicrotask(() => expandBtnRef.current?.focus());
            }
          }}
        >
          <div
            ref={modalDialogRef}
            role="dialog"
            aria-modal="true"
            aria-labelledby="expanded-hotspot-dialog-title"
            className="max-h-[94vh] w-full max-w-6xl space-y-4 overflow-y-auto rounded-2xl border border-border bg-surface p-4 shadow-[var(--shadow-elevated)] sm:p-6"
          >
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border pb-3">
              <div>
                <p className="type-caption text-primary">Interactive Design View</p>
                <h3
                  id="expanded-hotspot-dialog-title"
                  className="type-h4 text-foreground"
                >
                  Shop Your Design
                </h3>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <Button
                  variant="outline"
                  size="sm"
                  aria-pressed={hotspotsVisible}
                  onClick={onToggleHotspots}
                  disabled={hotspotCapableCount === 0}
                  className="rounded-[4px]"
                >
                  {hotspotsVisible ? "Hide Hotspots" : "Show Hotspots"}
                </Button>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => void handleToggleFullscreen()}
                  className="rounded-[4px]"
                >
                  Fullscreen
                </Button>
                <button
                  ref={modalCloseBtnRef}
                  type="button"
                  onClick={() => {
                    if (document.fullscreenElement) {
                      void document.exitFullscreen().catch(() => {});
                    }
                    setExpanded(false);
                    queueMicrotask(() => expandBtnRef.current?.focus());
                  }}
                  className={buttonVariants({
                    variant: "primary",
                    size: "sm",
                    className: "rounded-[4px]",
                  })}
                >
                  Close
                </button>
              </div>
            </div>
            {renderStage(modalStageRef, modalSize, true)}
          </div>
        </div>
      ) : null}
    </div>
  );
}
