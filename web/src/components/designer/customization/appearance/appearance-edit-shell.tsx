"use client";

import { useEffect, useState, type ReactNode } from "react";
import { FormError } from "@/components/auth/form-error";
import { FormStatus } from "@/components/auth/form-status";
import { AppearanceComparisonPanel } from "@/components/designer/customization/appearance/appearance-comparison-panel";
import { AppearanceEditConfirmationDialog } from "@/components/designer/customization/appearance/appearance-edit-confirmation-dialog";
import { Badge, Button } from "@/components/ui";
import type {
  AppearanceEditEstimateResponse,
  AppearanceOperationType,
  FurnitureAppearanceEditResponse,
} from "@/types/appearance";
import type { NormalizedBoundingBox } from "@/types/furniture-recognition";
import type { FurnitureSelectionValidationResponse } from "@/types/selection";

export interface AppearanceEditShellProps {
  readonly title: string;
  readonly operationType: AppearanceOperationType;
  readonly sessionId: string | null;
  readonly sourceRevisionId: string | null;
  readonly targetLabel: string;
  readonly selectedValueLabel: string;
  readonly validationResult: FurnitureSelectionValidationResponse | null;
  readonly manualBox: NormalizedBoundingBox | null;
  readonly enabled: boolean;
  readonly canSubmitValue: boolean;
  readonly buildExtraFields: () => Record<string, unknown> | null;
  readonly onSelectResultRevision: (revisionId: string) => void;
  readonly children: ReactNode;
}

function extractError(payload: unknown, fallback: string): string {
  if (payload && typeof payload === "object" && "error" in payload) {
    const err = (payload as { error?: { message?: unknown } }).error;
    if (err && typeof err.message === "string" && err.message.trim()) return err.message;
  }
  return fallback;
}

/**
 * Shared fail-closed shell powering Color, Material, Texture, and Finish panels (PART 14.5).
 * Avoids duplicating estimate, consent, submit, bounded polling, and cancel logic.
 */
export function AppearanceEditShell({
  title,
  operationType,
  sessionId,
  sourceRevisionId,
  targetLabel,
  selectedValueLabel,
  validationResult,
  manualBox,
  enabled,
  canSubmitValue,
  buildExtraFields,
  onSelectResultRevision,
  children,
}: AppearanceEditShellProps) {
  const [userNotes, setUserNotes] = useState("");
  const [estimate, setEstimate] = useState<AppearanceEditEstimateResponse | null>(null);
  const [activeEdit, setActiveEdit] = useState<FurnitureAppearanceEditResponse | null>(null);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [noticeMsg, setNoticeMsg] = useState<string | null>(null);

  const canPrepare = Boolean(
    sessionId &&
      sourceRevisionId &&
      validationResult?.valid &&
      canSubmitValue &&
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
          const updated = (await res.json()) as FurnitureAppearanceEditResponse;
          setActiveEdit(updated);
          if (["queued", "processing", "pending_validation"].includes(updated.status)) {
            window.setTimeout(poll, Math.min(1500 * attempt, 8000));
          }
        }
      } catch {
        // Stop polling on transient failure; user can retry explicitly.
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
    const extra = buildExtraFields();
    if (!extra) return null;
    return {
      operation_type: operationType,
      customization_session_id: sessionId,
      source_revision_id: sourceRevisionId,
      selection_context: validationResult.selection_context,
      preservation_preferences: {
        preserve_silhouette: true,
        preserve_dimensions: true,
        preserve_position_and_orientation: true,
        preserve_unrelated_objects: true,
        preserve_lighting_and_reflections: true,
      },
      user_notes: userNotes.trim() || null,
      idempotency_key: `app-${operationType.replace("change_", "")}-${sourceRevisionId.slice(0, 8)}`,
      consent_accepted: consentAccepted,
      ...extra,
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
              ? "Appearance customization is disabled pending approved editing provider verification."
              : "Could not retrieve appearance edit estimate.",
          ),
        );
        return;
      }
      setEstimate(payload as AppearanceEditEstimateResponse);
      setConfirmOpen(true);
    } catch {
      setErrorMsg("Unable to reach the estimate endpoint.");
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
        setErrorMsg(extractError(payload, "Appearance edit request could not be accepted."));
        return;
      }
      setActiveEdit(payload as FurnitureAppearanceEditResponse);
    } catch {
      setConfirmOpen(false);
      setErrorMsg("Network error submitting appearance edit.");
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
        setActiveEdit((await res.json()) as FurnitureAppearanceEditResponse);
      }
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-3 rounded-xl border border-border bg-surface p-4">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border pb-2.5">
        <h3 className="type-label text-foreground">{title}</h3>
        <Badge variant={enabled ? "neutral" : "warning"}>
          {enabled ? "Ready" : "Disabled"}
        </Badge>
      </div>

      {!enabled ? (
        <p className="type-caption text-muted-foreground">
          Live {operationType.replace(/_/g, " ")} editing is disabled pending approved
          editing provider verification. Browsing swatches never triggers paid AI calls.
        </p>
      ) : null}

      {children}

      <label className="block space-y-1 text-xs">
        <span className="font-medium text-foreground">Optional instructions</span>
        <textarea
          rows={2}
          maxLength={300}
          value={userNotes}
          onChange={(e) => setUserNotes(e.target.value)}
          placeholder="Optional visual guidance (cannot replace furniture silhouette or architecture)"
          className="w-full rounded-[4px] border border-border bg-background px-2.5 py-1.5 text-xs text-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
        />
      </label>

      {noticeMsg ? <FormStatus tone="warning" title="Edit unavailable" message={noticeMsg} /> : null}
      {errorMsg ? <FormError title="Edit error" message={errorMsg} /> : null}

      <Button
        variant="primary"
        size="sm"
        fullWidth
        disabled={!canPrepare || !enabled || busy}
        onClick={() => void handleReviewEstimate()}
        className="rounded-[4px]"
      >
        {busy ? "Checking…" : `Review & Apply ${title}`}
      </Button>

      {activeEdit ? (
        <AppearanceComparisonPanel
          edit={activeEdit}
          cancelling={busy}
          onCancel={() => void handleCancelEdit()}
          onSelectResultRevision={onSelectResultRevision}
        />
      ) : null}

      <AppearanceEditConfirmationDialog
        open={confirmOpen}
        operationType={operationType}
        targetLabel={targetLabel}
        selectedValueLabel={selectedValueLabel}
        estimate={estimate}
        submitting={busy}
        onConfirm={(consent) => void handleSubmit(consent)}
        onClose={() => setConfirmOpen(false)}
      />
    </div>
  );
}
