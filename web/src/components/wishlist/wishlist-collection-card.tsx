"use client";

import Link from "next/link";
import { Badge, Button } from "@/components/ui";
import type { WishlistResponse } from "@/types/wishlist";

export interface WishlistCollectionCardProps {
  readonly collection: WishlistResponse;
  readonly active?: boolean;
  readonly busy?: boolean;
  readonly onRename?: (collection: WishlistResponse) => void;
  readonly onDelete?: (collection: WishlistResponse) => void;
}

export function WishlistCollectionCard({
  collection,
  active = false,
  busy = false,
  onRename,
  onDelete,
}: WishlistCollectionCardProps) {
  return (
    <article
      className={`flex flex-col gap-2 rounded-xl border p-3.5 text-xs transition-colors ${
        active
          ? "border-primary bg-primary/5"
          : "border-border bg-surface hover:border-border-strong"
      }`}
    >
      <div className="flex items-start justify-between gap-2">
        <Link
          href={`/wishlist/${encodeURIComponent(collection.id)}`}
          className="min-w-0 flex-1 space-y-0.5 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
        >
          <div className="flex flex-wrap items-center gap-1.5">
            <h3 className="truncate text-sm font-semibold text-foreground">
              {collection.name}
            </h3>
            {collection.is_default ? <Badge variant="neutral">Default</Badge> : null}
          </div>
          {collection.description ? (
            <p className="line-clamp-2 text-[11px] text-muted-foreground">
              {collection.description}
            </p>
          ) : null}
        </Link>
        <Badge variant="neutral" className="shrink-0 tabular-nums">
          {collection.item_count} item{collection.item_count === 1 ? "" : "s"}
        </Badge>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2 pt-1 text-[11px] text-muted-foreground">
        <span>{collection.room_name ? `Room: ${collection.room_name}` : "Unassigned room"}</span>
        <div className="flex gap-1.5">
          {onRename ? (
            <Button
              variant="outline"
              size="sm"
              disabled={busy}
              onClick={() => onRename(collection)}
              className="rounded-[4px]"
            >
              Edit
            </Button>
          ) : null}
          {!collection.is_default && onDelete ? (
            <Button
              variant="outline"
              size="sm"
              disabled={busy}
              onClick={() => onDelete(collection)}
              className="rounded-[4px]"
            >
              Delete
            </Button>
          ) : null}
        </div>
      </div>
    </article>
  );
}
