"use client";

import { useState } from "react";
import { RevisionBranchTree } from "@/components/designer/customization/history/revision-branch-tree";
import { RevisionComparisonPanel } from "@/components/designer/customization/history/revision-comparison-panel";
import { RevisionRestoreDialog } from "@/components/designer/customization/history/revision-restore-dialog";
import { RevisionTimeline } from "@/components/designer/customization/history/revision-timeline";
import { Badge, Button } from "@/components/ui";
import type { DesignRevisionResponse } from "@/types/customization";
import type {
  RevisionHistoryItem,
  RevisionTreeResponse,
} from "@/types/revision-history";

export interface DesignHistoryPanelProps {
  readonly revisions: ReadonlyArray<DesignRevisionResponse>;
  readonly revisionTree: RevisionTreeResponse | null;
  readonly currentRevisionId: string | null;
  readonly sessionArchived: boolean;
  readonly busy: boolean;
  readonly signedImageUrl: string | null;
  readonly thumbnailUrls?: Record<string, string | null>;
  readonly onSelectRevision: (revisionId: string) => void;
}

function toHistoryItem(rev: DesignRevisionResponse): RevisionHistoryItem {
  return {
    id: rev.id,
    customization_session_id: rev.customization_session_id,
    parent_revision_id: rev.parent_revision_id,
    generated_design_id: rev.generated_design_id,
    edit_request_id: rev.edit_request_id,
    revision_number: rev.revision_number,
    operation_type: null,
    operation_description: rev.is_initial_revision
      ? "Initial AI-generated design"
      : "Customization revision",
    revision_status: rev.revision_status,
    is_initial_revision: rev.is_initial_revision,
    recognition_state: rev.recognition_state,
    image_available: rev.revision_status === "available",
    geometry_evaluation_status: "not_evaluated",
    edit_quality_status: "not_evaluated",
    eligible_child_ids: [],
    created_by: rev.created_by,
    created_at: rev.created_at,
  };
}

function flattenTree(tree: RevisionTreeResponse | null): RevisionHistoryItem[] {
  if (!tree) return [];
  const out: RevisionHistoryItem[] = [];
  const visit = (nodes: RevisionTreeResponse["root_nodes"]) => {
    for (const n of nodes) {
      out.push(n.revision);
      visit(n.children);
    }
  };
  visit(tree.root_nodes);
  return out.sort((a, b) => a.revision_number - b.revision_number);
}

/**
 * Unified Design Revision History panel supporting Timeline, Branch Tree,
 * Restoration confirmation dialog, and Revision Comparison (PART 14.6).
 */
export function DesignHistoryPanel({
  revisions,
  revisionTree,
  currentRevisionId,
  sessionArchived,
  busy,
  signedImageUrl,
  thumbnailUrls = {},
  onSelectRevision,
}: DesignHistoryPanelProps) {
  const [view, setView] = useState<"timeline" | "tree">("timeline");
  const [restoreTarget, setRestoreTarget] = useState<RevisionHistoryItem | null>(null);
  const [compareTarget, setCompareTarget] = useState<RevisionHistoryItem | null>(null);

  const items: RevisionHistoryItem[] =
    revisionTree && revisionTree.root_nodes.length > 0
      ? flattenTree(revisionTree)
      : revisions.map(toHistoryItem);

  const currentItem = items.find((i) => i.id === currentRevisionId) ?? null;

  return (
    <section
      aria-labelledby="design-history-heading"
      className="space-y-3 rounded-xl border border-border bg-background/60 p-4 sm:p-5"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="space-y-0.5">
          <div className="flex flex-wrap items-center gap-2">
            <h2 id="design-history-heading" className="type-label text-foreground">
              Design Revision History ({items.length})
            </h2>
            {revisionTree?.truncated ? <Badge variant="warning">Truncated</Badge> : null}
          </div>
          <p className="type-caption text-muted-foreground">
            Immutable history preserves all branches. Browsing, Undo, Redo, and
            restoration consume zero AI credits and do not refund prior usage.
          </p>
        </div>

        <div className="flex gap-1" role="group" aria-label="History view mode">
          <Button
            variant={view === "timeline" ? "primary" : "outline"}
            size="sm"
            onClick={() => setView("timeline")}
            className="rounded-[4px]"
          >
            Timeline
          </Button>
          <Button
            variant={view === "tree" ? "primary" : "outline"}
            size="sm"
            disabled={!revisionTree}
            onClick={() => setView("tree")}
            className="rounded-[4px]"
          >
            Branches
          </Button>
        </div>
      </div>

      {view === "timeline" ? (
        <RevisionTimeline
          items={items}
          currentRevisionId={currentRevisionId}
          sessionArchived={sessionArchived}
          busy={busy}
          thumbnailUrls={thumbnailUrls}
          onRequestRestore={setRestoreTarget}
          onRequestCompare={setCompareTarget}
        />
      ) : (
        <RevisionBranchTree
          rootNodes={revisionTree?.root_nodes ?? []}
          currentRevisionId={currentRevisionId}
          sessionArchived={sessionArchived}
          truncated={Boolean(revisionTree?.truncated)}
          busy={busy}
          onRequestRestore={setRestoreTarget}
        />
      )}

      {compareTarget && currentItem ? (
        <RevisionComparisonPanel
          leftRevision={compareTarget}
          rightRevision={currentItem}
          leftImageUrl={thumbnailUrls[compareTarget.id] ?? null}
          rightImageUrl={thumbnailUrls[currentItem.id] ?? signedImageUrl}
          onClose={() => setCompareTarget(null)}
        />
      ) : null}

      <RevisionRestoreDialog
        open={restoreTarget !== null}
        targetRevision={restoreTarget}
        restoring={busy}
        onConfirm={(revId) => {
          setRestoreTarget(null);
          onSelectRevision(revId);
        }}
        onClose={() => setRestoreTarget(null)}
      />
    </section>
  );
}
