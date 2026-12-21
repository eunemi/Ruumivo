"use client";

import { RevisionThumbnailCard } from "@/components/designer/customization/history/revision-thumbnail-card";
import type { RevisionHistoryItem } from "@/types/revision-history";

export interface RevisionTimelineProps {
  readonly items: ReadonlyArray<RevisionHistoryItem>;
  readonly currentRevisionId: string | null;
  readonly sessionArchived: boolean;
  readonly busy: boolean;
  readonly thumbnailUrls?: Record<string, string | null>;
  readonly onRequestRestore: (item: RevisionHistoryItem) => void;
  readonly onRequestCompare: (item: RevisionHistoryItem) => void;
}

export function RevisionTimeline({
  items,
  currentRevisionId,
  sessionArchived,
  busy,
  thumbnailUrls = {},
  onRequestRestore,
  onRequestCompare,
}: RevisionTimelineProps) {
  if (items.length === 0) {
    return (
      <div className="rounded-xl border border-dashed border-border bg-background/50 p-4 text-center">
        <p className="type-body-sm text-muted-foreground">
          No immutable revisions recorded yet.
        </p>
      </div>
    );
  }

  return (
    <ul className="space-y-2" aria-label="Revision timeline">
      {items.map((item) => (
        <li key={item.id}>
          <RevisionThumbnailCard
            item={item}
            isCurrent={item.id === currentRevisionId}
            thumbnailUrl={thumbnailUrls[item.id] ?? null}
            sessionArchived={sessionArchived}
            busy={busy}
            onRequestRestore={onRequestRestore}
            onRequestCompare={onRequestCompare}
          />
        </li>
      ))}
    </ul>
  );
}
