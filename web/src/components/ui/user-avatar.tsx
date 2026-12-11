"use client";

import { useState } from "react";
import { cn } from "@/lib/cn";

export type UserAvatarSize = "xs" | "sm" | "md" | "lg";

export interface UserAvatarProps {
  readonly name: string;
  readonly initials: string;
  readonly avatarUrl?: string | null;
  readonly size?: UserAvatarSize;
  readonly decorative?: boolean;
  readonly className?: string;
}

const SIZE_CLASSES: Record<
  UserAvatarSize,
  { readonly frame: string; readonly text: string; readonly px: number }
> = {
  xs: { frame: "size-7", text: "text-xs", px: 28 },
  sm: { frame: "size-9", text: "text-xs", px: 36 },
  md: { frame: "size-14", text: "text-base", px: 56 },
  lg: { frame: "size-20 sm:size-22", text: "text-xl sm:text-2xl", px: 88 },
};

/**
 * Displays a user's private signed avatar photo or gracefully falls back to olive monogram initials.
 */
export function UserAvatar({
  name,
  initials,
  avatarUrl,
  size = "sm",
  decorative = false,
  className,
}: UserAvatarProps) {
  const [failedUrl, setFailedUrl] = useState<string | null>(null);
  const sizeMeta = SIZE_CLASSES[size];
  const shouldRenderImage = Boolean(avatarUrl && failedUrl !== avatarUrl);

  return (
    <span
      aria-hidden={decorative ? true : undefined}
      className={cn(
        "relative inline-flex shrink-0 items-center justify-center overflow-hidden rounded-full border border-border bg-primary font-sans font-semibold text-primary-foreground select-none",
        sizeMeta.frame,
        sizeMeta.text,
        className,
      )}
    >
      {shouldRenderImage && avatarUrl ? (
        // Native <img> renders ephemeral per-user signed URLs without routing private images through /_next/image cache.
        // eslint-disable-next-line @next/next/no-img-element
        <img
          src={avatarUrl}
          alt={decorative ? "" : `${name} profile photo`}
          width={sizeMeta.px}
          height={sizeMeta.px}
          decoding="async"
          referrerPolicy="no-referrer"
          onError={() => setFailedUrl(avatarUrl)}
          className="h-full w-full object-cover"
        />
      ) : (
        <span aria-hidden="true">{initials}</span>
      )}
    </span>
  );
}
