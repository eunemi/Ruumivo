"use client";

import { useState, type KeyboardEvent } from "react";
import { FormError } from "@/components/auth/form-error";
import { Badge, Button, Input } from "@/components/ui";
import {
  MAX_PRESERVE_REPLACE_ITEMS,
  MAX_SHORT_TEXT_LENGTH,
} from "@/lib/designer/constants";
import { normalizeShortTextItem } from "@/lib/designer/validation";

export interface FurniturePreferencesProps {
  readonly itemsToPreserve: ReadonlyArray<string>;
  readonly itemsToReplace: ReadonlyArray<string>;
  readonly disabled: boolean;
  readonly conflictErrors: ReadonlyArray<string>;
  readonly onChangePreserve: (next: ReadonlyArray<string>) => void;
  readonly onChangeReplace: (next: ReadonlyArray<string>) => void;
}

function ItemChipEditor({
  idPrefix,
  label,
  placeholder,
  items,
  disabled,
  badgeVariant,
  onChange,
}: {
  readonly idPrefix: string;
  readonly label: string;
  readonly placeholder: string;
  readonly items: ReadonlyArray<string>;
  readonly disabled: boolean;
  readonly badgeVariant: "success" | "accent";
  readonly onChange: (next: ReadonlyArray<string>) => void;
}) {
  const [draft, setDraft] = useState("");
  const atLimit = items.length >= MAX_PRESERVE_REPLACE_ITEMS;

  const commitDraft = () => {
    if (disabled || atLimit) {
      return;
    }
    const cleaned = normalizeShortTextItem(draft);
    if (!cleaned) {
      return;
    }
    const exists = items.some(
      (item) => item.toLowerCase() === cleaned.toLowerCase(),
    );
    if (!exists) {
      onChange([...items, cleaned]);
    }
    setDraft("");
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === "Enter") {
      event.preventDefault();
      commitDraft();
    }
  };

  return (
    <div className="space-y-2.5 rounded-xl border border-border bg-secondary/30 p-3.5">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-end">
        <Input
          id={`${idPrefix}-input`}
          label={label}
          placeholder={placeholder}
          value={draft}
          disabled={disabled || atLimit}
          maxLength={MAX_SHORT_TEXT_LENGTH}
          containerClassName="flex-1"
          hint={`${items.length}/${MAX_PRESERVE_REPLACE_ITEMS} items`}
          onChange={(event) => setDraft(event.target.value)}
          onKeyDown={handleKeyDown}
        />
        <Button
          variant="secondary"
          size="md"
          disabled={disabled || atLimit || !draft.trim()}
          onClick={commitDraft}
        >
          Add Item
        </Button>
      </div>

      {items.length > 0 ? (
        <ul className="flex flex-wrap gap-2" aria-label={label}>
          {items.map((item) => (
            <li key={item}>
              <Badge
                variant={badgeVariant}
                className="gap-1.5 py-1 pl-2.5 pr-1.5 text-xs"
              >
                <span className="[overflow-wrap:anywhere]">{item}</span>
                <button
                  type="button"
                  disabled={disabled}
                  aria-label={`Remove ${item} from ${label}`}
                  onClick={() =>
                    onChange(items.filter((entry) => entry !== item))
                  }
                  className="inline-flex size-5 items-center justify-center rounded-full text-current hover:bg-foreground/10 focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-ring disabled:opacity-50"
                >
                  ×
                </button>
              </Badge>
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}

/**
 * User-entered furniture preservation and replacement preferences mapped to
 * `items_to_preserve` and `items_to_replace`. Does not fabricate auto-detected objects.
 */
export function FurniturePreferences({
  itemsToPreserve,
  itemsToReplace,
  disabled,
  conflictErrors,
  onChangePreserve,
  onChangeReplace,
}: FurniturePreferencesProps) {
  return (
    <div className="space-y-4">
      <div className="space-y-1">
        <h3 className="type-h4 text-foreground">
          Furniture Preservation Preferences (Optional)
        </h3>
        <p className="type-caption text-muted-foreground">
          Name movable items you want to keep or replace. Core architecture
          (walls, windows, doors, ceiling height, and camera perspective) is
          always locked and preserved automatically.
        </p>
      </div>

      <div className="grid gap-3">
        <ItemChipEditor
          idPrefix="preserve-items"
          label="Items to Preserve"
          placeholder="e.g. Teak sofa, brass floor lamp"
          items={itemsToPreserve}
          disabled={disabled}
          badgeVariant="success"
          onChange={onChangePreserve}
        />

        <ItemChipEditor
          idPrefix="replace-items"
          label="Movable Items to Replace"
          placeholder="e.g. Coffee table, curtains, accent rug"
          items={itemsToReplace}
          disabled={disabled}
          badgeVariant="accent"
          onChange={onChangeReplace}
        />
      </div>

      <div className="flex items-start gap-2 rounded-lg border border-border bg-background px-3.5 py-2.5 text-xs text-muted-foreground">
        <span aria-hidden="true" className="font-semibold text-primary">
          Locked
        </span>
        <span>
          Architectural preservation is enforced by Ruumivo backend rules and
          cannot be disabled.
        </span>
      </div>

      {conflictErrors.length > 0 ? (
        <div className="space-y-2">
          {conflictErrors.map((err) => (
            <FormError key={err} message={err} />
          ))}
        </div>
      ) : null}
    </div>
  );
}
