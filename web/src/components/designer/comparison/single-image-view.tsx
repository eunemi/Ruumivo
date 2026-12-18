"use client";

import { Badge } from "@/components/ui";

export interface SingleImageViewProps {
  readonly src: string;
  readonly alt: string;
  readonly badgeLabel: string;
  readonly badgeVariant: "neutral" | "primary";
  readonly caption: string;
  readonly onError: () => void;
}

/**
 * Accessible standalone Original or Generated image view preserving the complete image frame.
 */
export function SingleImageView({
  src,
  alt,
  badgeLabel,
  badgeVariant,
  caption,
  onError,
}: SingleImageViewProps) {
  return (
    <figure className="space-y-2 rounded-2xl border border-border bg-secondary/35 p-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Badge variant={badgeVariant}>{badgeLabel}</Badge>
        <span className="type-caption tabular-nums text-muted-foreground">
          {caption}
        </span>
      </div>
      <div className="relative max-h-[70dvh] aspect-[4/3] w-full overflow-hidden rounded-xl border border-border bg-background">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img
          src={src}
          alt={alt}
          referrerPolicy="no-referrer"
          decoding="async"
          onError={onError}
          className="h-full w-full object-contain"
        />
      </div>
    </figure>
  );
}
