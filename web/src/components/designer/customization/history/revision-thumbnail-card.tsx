"use client";

import { Badge, Button } from "@/components/ui";
import { isSafePrivateImageUrl } from "@/lib/designer/validation";
import type { RevisionHistoryItem } from "@/types/revision-history";

export interface RevisionThumbnailCardProps {
  readonly item: RevisionHistoryItem;
  readonly isCurrent: boolean;
  readonly thumbnailUrl?: string | null;
  readonly sessionArchived: boolean;
  readonly busy: boolean;
  readonly onRequestRestore: (item: RevisionHistoryItem) => void;
  readonly onRequestCompare: (item: RevisionHistoryItem) => void;
}

/**
 * Displays immutable revision metadata & optional private signed thumbnail (never cached
 * in browser storage, never passed through `/_next/image`).
 */
export function RevisionThumbnailCard({
  item,
  isCurrent,
  thumbnailUrl = null,
  sessionArchived,
  busy,
  onRequestRestore,
  onRequestCompare,
}: RevisionThumbnailCardProps) {
  const safeThumb = thumbnailUrl && isSafePrivateImageUrl(thumbnailUrl) ? thumbnailUrl : null;
  const canRestore =
    !isCurrent &&
    !sessionArchived &&
    item.revision_status === "available" &&
    item.image_available &&
    !busy;
  const formattedTime = new Date(item.created_at).toLocaleString("en-IN", {
    dateStyle: "medium",
    timeStyle: "short",
  });

  return (
    <article
      className={`flex flex-col gap-3 rounded-lg border p-3 sm:flex-row sm:items-center ${
        isCurrent ? "border-primary bg-primary/8" : "border-border bg-surface"
      }`}
    >
      <div className="relative flex aspect-[4/3] w-full shrink-0 items-center justify-center overflow-hidden rounded border border-border bg-secondary/40 sm:w-20">
        {safeThumb && item.image_available ? (
          // eslint-disable-next-line @next/next/no-img-element
          <img
            src={safeThumb}
            alt={`Revision ${item.revision_number}: ${item.operation_description}`}
            referrerPolicy="no-referrer"
            decoding="async"
            className="h-full w-full object-contain"
          />
        ) : (
          <span className="px-1 text-center text-[10px] font-medium text-muted-foreground">
            {item.image_available ? `Rev ${item.revision_number}` : "Unavailable"}
          </span>
        )}
      </div>

      <div className="min-w-0 flex-1 space-y-1">
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="font-sans text-sm font-semibold tabular-nums text-foreground">
            Revision {item.revision_number}
          </span>
          <span className="text-xs text-muted-foreground">· {item.operation_description}</span>
          {isCurrent ? (
            <Badge variant="success">Current</Badge>
          ) : !item.image_available ? (
            <Badge variant="warning">Image unavailable</Badge>
          ) : (
            <Badge variant={item.revision_status === "available" ? "neutral" : "warning"}>
              {item.revision_status.replace(/_/g, " ")}
            </Badge>
          )}
        </div>
        <p className="type-caption text-muted-foreground tabular-nums">
          {formattedTime}
          {item.parent_revision_id ? ` · Parent: ${item.parent_revision_id.slice(0, 8)}…` : " · Root"}
          {item.eligible_child_ids.length > 1 ? ` · ${item.eligible_child_ids.length} branches` : ""}
        </p>
      </div>

      <div className="flex shrink-0 flex-wrap gap-1.5">
        {item.image_available && item.revision_status === "available" ? (
          <Button
            variant="outline"
            size="sm"
            onClick={() => onRequestCompare(item)}
            className="rounded-[4px]"
          >
            Compare
          </Button>
        ) : null}
        {isCurrent ? (
          <span className="self-center px-1 type-caption font-medium text-primary">
            Active
          </span>
        ) : (
          <Button
            variant="outline"
            size="sm"
            disabled={!canRestore}
            onClick={() => onRequestRestore(item)}
            className="rounded-[4px]"
          >
            Restore
          </Button>
        )}
      </div>
    </article>
  );
}
