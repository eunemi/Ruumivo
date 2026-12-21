"use client";

import { Badge, Button } from "@/components/ui";
import type {
  RevisionHistoryItem,
  RevisionTreeNode,
} from "@/types/revision-history";

export interface RevisionBranchTreeProps {
  readonly rootNodes: ReadonlyArray<RevisionTreeNode>;
  readonly currentRevisionId: string | null;
  readonly sessionArchived: boolean;
  readonly truncated: boolean;
  readonly busy: boolean;
  readonly onRequestRestore: (item: RevisionHistoryItem) => void;
}

function BranchNodeItem({
  node,
  currentRevisionId,
  sessionArchived,
  busy,
  onRequestRestore,
}: {
  readonly node: RevisionTreeNode;
  readonly currentRevisionId: string | null;
  readonly sessionArchived: boolean;
  readonly busy: boolean;
  readonly onRequestRestore: (item: RevisionHistoryItem) => void;
}) {
  const { revision } = node;
  const isCurrent = revision.id === currentRevisionId;
  const canRestore =
    !isCurrent &&
    !sessionArchived &&
    revision.revision_status === "available" &&
    revision.image_available &&
    !busy;

  return (
    <li className="space-y-1.5">
      <div
        style={{ marginLeft: Math.min(node.depth, 6) * 14 }}
        className={`flex flex-wrap items-center justify-between gap-2 rounded-lg border px-2.5 py-2 text-xs ${
          isCurrent ? "border-primary bg-primary/10" : "border-border bg-surface"
        }`}
      >
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="font-semibold tabular-nums text-foreground">
            Rev {revision.revision_number}
          </span>
          <span className="text-muted-foreground">{revision.operation_description}</span>
          {isCurrent ? <Badge variant="success">Current</Badge> : null}
          {!revision.image_available ? <Badge variant="warning">Unavailable</Badge> : null}
          {node.child_count > 1 ? (
            <Badge variant="neutral">{node.child_count} branches</Badge>
          ) : null}
        </div>
        {!isCurrent ? (
          <Button
            variant="outline"
            size="sm"
            disabled={!canRestore}
            onClick={() => onRequestRestore(revision)}
            className="rounded-[4px]"
          >
            Restore
          </Button>
        ) : null}
      </div>
      {node.children.length > 0 ? (
        <ul className="space-y-1.5 border-l border-border pl-2">
          {node.children.map((ch) => (
            <BranchNodeItem
              key={ch.revision.id}
              node={ch}
              currentRevisionId={currentRevisionId}
              sessionArchived={sessionArchived}
              busy={busy}
              onRequestRestore={onRequestRestore}
            />
          ))}
        </ul>
      ) : null}
      {node.has_more_children ? (
        <p className="pl-4 type-caption text-muted-foreground">
          Additional branch nodes truncated by safety limit.
        </p>
      ) : null}
    </li>
  );
}

/**
 * Bounded DAG tree visualizer preserving all alternative revision branches (PART 14.6).
 */
export function RevisionBranchTree({
  rootNodes,
  currentRevisionId,
  sessionArchived,
  truncated,
  busy,
  onRequestRestore,
}: RevisionBranchTreeProps) {
  if (rootNodes.length === 0) {
    return (
      <p className="type-caption text-muted-foreground">
        No branching revision tree loaded yet.
      </p>
    );
  }

  return (
    <div className="space-y-2">
      <ul className="space-y-2" aria-label="Revision branch tree">
        {rootNodes.map((root) => (
          <BranchNodeItem
            key={root.revision.id}
            node={root}
            currentRevisionId={currentRevisionId}
            sessionArchived={sessionArchived}
            busy={busy}
            onRequestRestore={onRequestRestore}
          />
        ))}
      </ul>
      {truncated ? (
        <p className="type-caption text-warning">
          Large revision tree truncated at server retrieval limit; load a specific subtree to inspect deeper branches.
        </p>
      ) : null}
    </div>
  );
}
