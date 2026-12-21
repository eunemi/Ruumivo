"use client";

import { useState } from "react";
import { Badge, Button } from "@/components/ui";
import type { RevisionNavigationStateResponse } from "@/types/revision-history";

export interface UndoRedoToolbarProps {
  readonly navigationState: RevisionNavigationStateResponse | null;
  readonly busy: boolean;
  readonly sessionArchived: boolean;
  readonly onUndo: () => void;
  readonly onRedo: (targetRevisionId?: string) => void;
}

/**
 * Server-authoritative Undo/Redo toolbar (PART 14.6).
 * Disables actions strictly from confirmed navigation state — never simulates success
 * or triggers paid AI calls / credit refunds.
 */
export function UndoRedoToolbar({
  navigationState,
  busy,
  sessionArchived,
  onUndo,
  onRedo,
}: UndoRedoToolbarProps) {
  const [branchChoice, setBranchChoice] = useState<string>("");

  const canUndo = Boolean(navigationState?.undo_available && !sessionArchived && !busy);
  const canRedo = Boolean(navigationState?.redo_available && !sessionArchived && !busy);
  const redoAmbiguous = Boolean(navigationState?.redo_ambiguous);
  const children = navigationState?.eligible_child_revisions ?? [];

  return (
    <div
      role="toolbar"
      aria-label="Design revision undo and redo controls"
      className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-border bg-surface px-3 py-2"
    >
      <div className="flex flex-wrap items-center gap-2">
        <Button
          variant="outline"
          size="sm"
          disabled={!canUndo}
          onClick={onUndo}
          aria-label="Undo to previous revision (Ctrl+Z)"
          className="rounded-[4px]"
        >
          ↶ Undo
        </Button>

        {redoAmbiguous && children.length > 1 ? (
          <div className="flex flex-wrap items-center gap-1.5">
            <label htmlFor="redo-branch-select" className="sr-only">
              Choose branch to redo
            </label>
            <select
              id="redo-branch-select"
              value={branchChoice}
              onChange={(e) => setBranchChoice(e.target.value)}
              disabled={!canRedo}
              className="rounded-[4px] border border-border bg-background px-2 py-1 text-xs text-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
            >
              <option value="">Select branch…</option>
              {children.map((ch) => (
                <option key={ch.id} value={ch.id}>
                  Rev {ch.revision_number} — {ch.operation_description}
                </option>
              ))}
            </select>
            <Button
              variant="outline"
              size="sm"
              disabled={!canRedo || !branchChoice}
              onClick={() => {
                if (branchChoice) onRedo(branchChoice);
              }}
              aria-label="Redo selected branch"
              className="rounded-[4px]"
            >
              Redo Branch ↷
            </Button>
          </div>
        ) : (
          <Button
            variant="outline"
            size="sm"
            disabled={!canRedo}
            onClick={() => onRedo(navigationState?.redo_target_revision_id ?? undefined)}
            aria-label="Redo to next revision (Ctrl+Shift+Z)"
            className="rounded-[4px]"
          >
            Redo ↷
          </Button>
        )}
      </div>

      <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
        {navigationState ? (
          <Badge variant="neutral">v{navigationState.session_version}</Badge>
        ) : null}
        <span className="hidden sm:inline">
          Ctrl/Cmd+Z Undo · Ctrl/Cmd+Shift+Z Redo (zero AI credits)
        </span>
      </div>
    </div>
  );
}
