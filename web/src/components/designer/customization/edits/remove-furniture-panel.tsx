"use client";

import { useEffect, useState } from "react";
import { FormError } from "@/components/auth/form-error";
import { FormStatus } from "@/components/auth/form-status";
import { CustomizationProgressPanel } from "@/components/designer/customization/edits/customization-progress-panel";
import { DesignEditResultComparison } from "@/components/designer/customization/edits/design-edit-result-comparison";
import { FurnitureEditConfirmationDialog } from "@/components/designer/customization/edits/furniture-edit-confirmation-dialog";
import { Badge, Button } from "@/components/ui";
import {
  DEFAULT_BACKGROUND_PRESERVATION,
  type BackgroundPreservationPreferences,
  type FurnitureEditEstimateResponse,
  type FurnitureEditResponse,
} from "@/types/furniture-edits";
import type { NormalizedBoundingBox } from "@/types/furniture-recognition";
import type { FurnitureSelectionValidationResponse } from "@/types/selection";

export interface RemoveFurniturePanelProps {
  readonly sessionId: string | null;
  readonly sourceRevisionId: string | null;
  readonly targetLabel: string;
  readonly validationResult: FurnitureSelectionValidationResponse | null;
  readonly manualBox: NormalizedBoundingBox | null;
  readonly removalEnabled: boolean;
  readonly onSelectResultRevision: (revisionId: string) => void;
}

function extractError(payload: unknown, fallback: string): string {
  if (payload && typeof payload === "object" && "error" in payload) {
    const err = (payload as { error?: { message?: unknown } }).error;
    if (err && typeof err.message === "string" && err.message.trim()) return err.message;
  }
  return fallback;
}

const PRESERVATION_LABELS: ReadonlyArray<{
  readonly key: keyof BackgroundPreservationPreferences;
  readonly label: string;
}> = [
  { key: "preserve_surrounding_furniture", label: "Preserve unrelated furniture" },
  { key: "preserve_flooring_pattern", label: "Reconstruct continuous flooring pattern" },
  { key: "preserve_wall_texture", label: "Reconstruct coherent wall texture" },
  { key: "preserve_lighting_and_shadows", label: "Keep lighting consistent & clear object shadow" },
  { key: "preserve_perspective", label: "Preserve camera perspective" },
];

/**
 * AI Furniture Removal control panel (PART 14.4).
 * Clearly distinguishes AI-generated background reconstruction from recovery of
 * actual hidden room surfaces and blocks architectural demolition requests.
 */
export function RemoveFurniturePanel({
  sessionId,
  sourceRevisionId,
  targetLabel,
  validationResult,
  manualBox,
  removalEnabled,
  onSelectResultRevision,
}: RemoveFurniturePanelProps) {
  const [preservation, setPreservation] = useState<BackgroundPreservationPreferences>(
    DEFAULT_BACKGROUND_PRESERVATION,
  );
  const [userNotes, setUserNotes] = useState("");
  const [estimate, setEstimate] = useState<FurnitureEditEstimateResponse | null>(null);
  const [activeEdit, setActiveEdit] = useState<FurnitureEditResponse | null>(null);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [noticeMsg, setNoticeMsg] = useState<string | null>(null);

  const canPrepare = Boolean(
    sessionId &&
      sourceRevisionId &&
      validationResult?.valid &&
      (validationResult.selection_context.normalized_bounding_box || manualBox),
  );

  useEffect(() => {
    if (
      !sessionId ||
      !activeEdit ||
      !["queued", "processing", "pending_validation"].includes(activeEdit.status)
    ) {
      return;
    }
    let cancelled = false;
    let attempt = 0;
    const MAX_POLLS = 8;

    const poll = async () => {
      if (cancelled || attempt >= MAX_POLLS) return;
      attempt += 1;
      try {
        const res = await fetch(
          `/api/designer/customization-sessions/${encodeURIComponent(sessionId)}/edits/${encodeURIComponent(activeEdit.edit_id)}`,
          { method: "GET", cache: "no-store" },
        );
        if (!cancelled && res.ok) {
          const updated = (await res.json()) as FurnitureEditResponse;
          setActiveEdit(updated);
          if (["queued", "processing", "pending_validation"].includes(updated.status)) {
            window.setTimeout(poll, Math.min(1500 * attempt, 8000));
          }
        }
      } catch {
        // Stop polling on transient failure; user can refresh explicitly.
      }
    };

    const timer = window.setTimeout(poll, 1500);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [activeEdit, sessionId]);

  const buildPayload = (consentAccepted: boolean) => {
    if (!sessionId || !sourceRevisionId || !validationResult) return null;
    return {
      operation_type: "remove_furniture" as const,
      customization_session_id: sessionId,
      source_revision_id: sourceRevisionId,
      selection_context: validationResult.selection_context,
      background_preservation_preferences: preservation,
      user_notes: userNotes.trim() || null,
      idempotency_key: `rem-${sourceRevisionId.slice(0, 8)}-${validationResult.selection_context.selection_type.slice(0, 6)}`,
      consent_accepted: consentAccepted,
    };
  };

  const handleReviewEstimate = async () => {
    const body = buildPayload(false);
    if (!sessionId || !body) return;
    setBusy(true);
    setErrorMsg(null);
    setNoticeMsg(null);
    try {
      const res = await fetch(
        `/api/designer/customization-sessions/${encodeURIComponent(sessionId)}/edits/estimate`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          cache: "no-store",
          body: JSON.stringify(body),
        },
      );
      const payload = (await res.json().catch(() => null)) as unknown;
      if (!res.ok) {
        setNoticeMsg(
          extractError(
            payload,
            res.status === 503
              ? "AI furniture removal is disabled pending approved inpainting provider verification."
              : "Could not retrieve removal estimate.",
          ),
        );
        return;
      }
      setEstimate(payload as FurnitureEditEstimateResponse);
      setConfirmOpen(true);
    } catch {
      setErrorMsg("Unable to contact the removal estimate endpoint.");
    } finally {
      setBusy(false);
    }
  };

  const handleSubmit = async (consentAccepted: boolean) => {
    const body = buildPayload(consentAccepted);
    if (!sessionId || !body) return;
    setBusy(true);
    setErrorMsg(null);
    try {
      const res = await fetch(
        `/api/designer/customization-sessions/${encodeURIComponent(sessionId)}/edits`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          cache: "no-store",
          body: JSON.stringify(body),
        },
      );
      const payload = (await res.json().catch(() => null)) as unknown;
      setConfirmOpen(false);
      if (!res.ok) {
        setErrorMsg(extractError(payload, "Removal request could not be accepted."));
        return;
      }
      setActiveEdit(payload as FurnitureEditResponse);
    } catch {
      setConfirmOpen(false);
      setErrorMsg("Network error submitting removal request.");
    } finally {
      setBusy(false);
    }
  };

  const handleCancelEdit = async () => {
    if (!sessionId || !activeEdit) return;
    setBusy(true);
    try {
      const res = await fetch(
        `/api/designer/customization-sessions/${encodeURIComponent(sessionId)}/edits/${encodeURIComponent(activeEdit.edit_id)}/cancel`,
        { method: "POST", cache: "no-store" },
      );
      if (res.ok) {
        setActiveEdit((await res.json()) as FurnitureEditResponse);
      }
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-3 rounded-xl border border-border bg-surface p-4">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border pb-2.5">
        <h3 className="type-label text-foreground">AI Furniture Removal</h3>
        <Badge variant={removalEnabled ? "neutral" : "warning"}>
          {removalEnabled ? "Ready" : "Disabled"}
        </Badge>
      </div>

      {!removalEnabled ? (
        <p className="type-caption text-muted-foreground">
          Live furniture removal is disabled pending approved inpainting provider
          verification, safety review, and spending authorization.
        </p>
      ) : null}

      <p className="type-caption text-muted-foreground">
        Select a recognized furniture item or draw a manual region around furniture
        only (protected walls, doors, windows, and fixed utilities are blocked).
        Exposed surfaces are synthesized via AI background reconstruction — NOT
        recovered ground-truth pixels.
      </p>

      <fieldset className="space-y-1.5 rounded-lg border border-border bg-background/50 p-3">
        <legend className="px-1 text-xs font-medium text-foreground">
          Background preservation
        </legend>
        {PRESERVATION_LABELS.map(({ key, label }) => (
          <label key={key} className="flex items-center gap-2 text-xs text-foreground">
            <input
              type="checkbox"
              checked={preservation[key]}
              onChange={(e) =>
                setPreservation((prev) => ({ ...prev, [key]: e.target.checked }))
              }
              className="h-3.5 w-3.5 rounded border-border text-primary focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
            />
            <span>{label}</span>
          </label>
        ))}
      </fieldset>

      <label className="block space-y-1 text-xs">
        <span className="font-medium text-foreground">Optional removal notes</span>
        <textarea
          rows={2}
          maxLength={300}
          value={userNotes}
          onChange={(e) => setUserNotes(e.target.value)}
          placeholder="e.g., keep nearby rug pattern continuous"
          className="w-full rounded-[4px] border border-border bg-background px-2.5 py-1.5 text-xs text-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
        />
      </label>

      {noticeMsg ? <FormStatus tone="warning" title="Removal unavailable" message={noticeMsg} /> : null}
      {errorMsg ? <FormError title="Removal error" message={errorMsg} /> : null}

      <Button
        variant="primary"
        size="sm"
        fullWidth
        disabled={!canPrepare || !removalEnabled || busy}
        onClick={() => void handleReviewEstimate()}
        className="rounded-[4px]"
      >
        {busy ? "Checking…" : `Review & Remove ${targetLabel}`}
      </Button>

      {activeEdit ? (
        <div className="space-y-3">
          <CustomizationProgressPanel
            edit={activeEdit}
            onCancel={() => void handleCancelEdit()}
            cancelling={busy}
          />
          <DesignEditResultComparison
            edit={activeEdit}
            onSelectResultRevision={onSelectResultRevision}
          />
        </div>
      ) : null}

      <FurnitureEditConfirmationDialog
        open={confirmOpen}
        operationType="remove_furniture"
        estimate={estimate}
        targetLabel={targetLabel}
        submitting={busy}
        onConfirm={(consent) => void handleSubmit(consent)}
        onClose={() => setConfirmOpen(false)}
      />
    </div>
  );
}
