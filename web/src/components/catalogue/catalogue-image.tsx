"use client";

import { useState } from "react";
import { cn } from "@/lib/cn";

export interface CatalogueSignedImageProps {
  readonly src: string | null | undefined;
  readonly alt: string;
  readonly className?: string;
  readonly containerClassName?: string;
  readonly fit?: "cover" | "contain";
  readonly placeholderLabel?: string;
  readonly width?: number | null;
  readonly height?: number | null;
}

/**
 * Renders short-lived signed catalogue media directly via native <img> so private
 * signed URLs NEVER enter Next.js's shared `/_next/image` optimization cache.
 */
export function CatalogueSignedImage({
  src,
  alt,
  className,
  containerClassName,
  fit = "cover",
  placeholderLabel = "Image unavailable",
  width,
  height,
}: CatalogueSignedImageProps) {
  const [failedSrc, setFailedSrc] = useState<string | null>(null);
  const canRender = Boolean(src) && src !== failedSrc;

  if (!canRender) {
    return (
      <div
        role="img"
        aria-label={alt || placeholderLabel}
        className={cn(
          "flex h-full w-full items-center justify-center bg-secondary/70 px-4 text-center",
          containerClassName,
        )}
      >
        <span className="type-caption text-muted-foreground">
          {placeholderLabel}
        </span>
      </div>
    );
  }

  return (
    // Intentional native <img> so private short-lived signed URLs bypass /_next/image shared cache.
    // eslint-disable-next-line @next/next/no-img-element
    <img
      src={src ?? ""}
      alt={alt}
      width={width ?? undefined}
      height={height ?? undefined}
      loading="lazy"
      decoding="async"
      referrerPolicy="no-referrer"
      onError={() => setFailedSrc(src ?? null)}
      className={cn(
        "h-full w-full",
        fit === "contain" ? "object-contain" : "object-cover",
        className,
      )}
    />
  );
}
