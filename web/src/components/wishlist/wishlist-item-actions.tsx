"use client";

import { useState } from "react";
import { Button } from "@/components/ui";
import { WishlistCollectionSelector } from "@/components/wishlist/wishlist-collection-selector";
import type {
  WishlistItemPriority,
  WishlistItemResponse,
  WishlistResponse,
} from "@/types/wishlist";

export interface WishlistItemActionsProps {
  readonly item: WishlistItemResponse;
  readonly collections: ReadonlyArray<WishlistResponse>;
  readonly busy: boolean;
  readonly onUpdatePriority: (itemId: string, priority: WishlistItemPriority) => void;
  readonly onUpdateNotes: (itemId: string, notes: string | null) => void;
  readonly onMove: (itemId: string, destinationId: string) => void;
  readonly onCopy: (itemId: string, destinationId: string) => void;
  readonly onAddToBudget: (item: WishlistItemResponse) => void;
  readonly onRemove: (itemId: string) => void;
}

export function WishlistItemActions({
  item,
  collections,
  busy,
  onUpdatePriority,
  onUpdateNotes,
  onMove,
  onCopy,
  onAddToBudget,
  onRemove,
}: WishlistItemActionsProps) {
  const otherCollections = collections.filter((c) => c.id !== item.wishlist_id);
  const [targetId, setTargetId] = useState(otherCollections[0]?.id ?? "");
  const [noteDraft, setNoteDraft] = useState(item.notes ?? "");
  const [editingNote, setEditingNote] = useState(false);

  return (
    <div className="space-y-2.5 border-t border-border pt-2.5 text-xs">
      <div className="flex flex-wrap items-center gap-2">
        <label className="flex items-center gap-1 text-[11px] text-muted-foreground">
          <span>Priority:</span>
          <select
            aria-label={`Priority for ${item.product_name}`}
            disabled={busy}
            value={item.priority}
            onChange={(e) => onUpdatePriority(item.id, e.target.value as WishlistItemPriority)}
            className="rounded-[4px] border border-border bg-background px-1.5 py-1 text-[11px] text-foreground"
          >
            <option value="high">High</option>
            <option value="normal">Normal</option>
            <option value="low">Low</option>
          </select>
        </label>

        <Button
          variant="outline"
          size="sm"
          disabled={busy}
          onClick={() => setEditingNote((v) => !v)}
          className="rounded-[4px]"
        >
          {item.notes ? "Edit note" : "Add note"}
        </Button>

        <Button
          variant="outline"
          size="sm"
          disabled={busy || !item.is_available_in_catalogue}
          onClick={() => onAddToBudget(item)}
          className="rounded-[4px]"
        >
          Add to budget
        </Button>

        <Button
          variant="outline"
          size="sm"
          disabled={busy}
          onClick={() => onRemove(item.id)}
          className="rounded-[4px]"
        >
          Remove
        </Button>
      </div>

      {editingNote ? (
        <div className="space-y-1.5">
          <textarea
            aria-label={`Private note for ${item.product_name}`}
            maxLength={1000}
            rows={2}
            value={noteDraft}
            onChange={(e) => setNoteDraft(e.target.value)}
            placeholder="Private note (only visible to you)"
            className="w-full rounded-[4px] border border-border bg-background px-2 py-1.5 text-xs text-foreground"
          />
          <div className="flex justify-end gap-1.5">
            <Button variant="outline" size="sm" onClick={() => setEditingNote(false)} className="rounded-[4px]">
              Cancel
            </Button>
            <Button
              variant="primary"
              size="sm"
              disabled={busy}
              onClick={() => {
                onUpdateNotes(item.id, noteDraft.trim() || null);
                setEditingNote(false);
              }}
              className="rounded-[4px]"
            >
              Save note
            </Button>
          </div>
        </div>
      ) : item.notes ? (
        <p className="rounded-lg bg-secondary/40 px-2.5 py-1.5 text-[11px] text-muted-foreground">
          {item.notes}
        </p>
      ) : null}

      {otherCollections.length > 0 ? (
        <div className="flex flex-wrap items-end gap-1.5">
          <div className="min-w-[140px] flex-1">
            <WishlistCollectionSelector
              id={`dest-${item.id}`}
              label="Other collection"
              collections={collections}
              excludeId={item.wishlist_id}
              value={targetId || otherCollections[0]?.id || ""}
              disabled={busy}
              onChange={setTargetId}
            />
          </div>
          <Button
            variant="outline"
            size="sm"
            disabled={busy || !(targetId || otherCollections[0]?.id)}
            onClick={() => {
              const dest = targetId || otherCollections[0]?.id;
              if (dest) onMove(item.id, dest);
            }}
            className="rounded-[4px]"
          >
            Move
          </Button>
          <Button
            variant="outline"
            size="sm"
            disabled={busy || !(targetId || otherCollections[0]?.id)}
            onClick={() => {
              const dest = targetId || otherCollections[0]?.id;
              if (dest) onCopy(item.id, dest);
            }}
            className="rounded-[4px]"
          >
            Copy
          </Button>
        </div>
      ) : null}
    </div>
  );
}
