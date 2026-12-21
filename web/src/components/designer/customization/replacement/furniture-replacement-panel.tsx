"use client";

import { useEffect, useState } from "react";
import { FormError } from "@/components/auth/form-error";
import { FormStatus } from "@/components/auth/form-status";
import type { SelectedReplacementCandidate } from "@/components/designer/customization/replacement-product-picker";
import { ReplacementConfirmationDialog } from "@/components/designer/customization/replacement/replacement-confirmation-dialog";
import { ReplacementProductPreview } from "@/components/designer/customization/replacement/replacement-product-preview";
import { ReplacementProgressPanel } from "@/components/designer/customization/replacement/replacement-progress-panel";
import { ReplacementResultComparison } from "@/components/designer/customization/replacement/replacement-result-comparison";
import { Badge, Button } from "@/components/ui";
import type { NormalizedBoundingBox } from "@/types/furniture-recognition";
import type {
  FurnitureReplacementEditResponse,
  FurnitureReplacementEstimateResponse,
} from "@/types/replacement";
import type { FurnitureSelectionValidationResponse } from "@/types/selection";

export interface FurnitureReplacementPanelProps {
  readonly sessionId: string | null;
  readonly sourceRevisionId: string | null;
  readonly targetLabel: string;
  readonly validationResult: FurnitureSelectionValidationResponse | null;
  readonly selectedCandidate: SelectedReplacementCandidate | null;
  readonly manualBox: NormalizedBoundingBox | null;
  readonly replacementEnabled: boolean;
  readonly onSelectResultRevision: (revisionId: string) => void;
}

function extractError(payload: unknown, fallback: string): string {
  if (payload && typeof payload === "object" && "error" in payload) {
    const err = (payload as { error?: { message?: unknown } }).error;
    if (err && typeof err.message === "string" && err.message.trim()) return err.message;
  }
  return fallback;
}

/**
 * End-to-end AI Furniture Replacement control panel inside CustomizationWorkspace (PART 14.3).
 * Stays fail-closed until approved editing providers, AI processing rights, and live DB wiring exist.
 * Uses bounded backoff polling and zero automatic retries on failed/uncertain jobs.
 */
export function FurnitureReplacementPanel({
  sessionId,
  sourceRevisionId,
  targetLabel,
  validationResult,
  selectedCandidate,
  manualBox,
  replacementEnabled,
  onSelectResultRevision,
}: FurnitureReplacementPanelProps) {
  const [estimate, setEstimate] = useState<FurnitureReplacementEstimateResponse | null>(null);
  const [activeEdit, setActiveEdit] = useState<FurnitureReplacementEditResponse | null>(null);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [noticeMsg, setNoticeMsg] = useState<string | null>(null);

  const canPrepare = Boolean(
    sessionId &&
      sourceRevisionId &&
      validationResult?.valid &&
      selectedCandidate?.referenceImageId &&
      (validationResult.selection_context.normalized_bounding_box || manualBox),
  );

  // Bounded backoff polling for non-terminal durable replacement jobs.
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
          const updated = (await res.json()) as FurnitureReplacementEditResponse;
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
    if (!sessionId || !sourceRevisionId || !validationResult || !selectedCandidate?.referenceImageId) {
      return null;
    }
    return {
      customization_session_id: sessionId,
      source_revision_id: sourceRevisionId,
      selection_context: validationResult.selection_context,
      replacement_product_id: selectedCandidate.product.id,
      replacement_variant_id: selectedCandidate.variantId,
      reference_image_id: selectedCandidate.referenceImageId,
      placement_preference: "preserve_zone",
      preservation_preferences: {
        preserve_surrounding_furniture: true,
        preserve_lighting_direction: true,
        preserve_flooring_and_walls: true,
      },
      idempotency_key: `repl-${sourceRevisionId.slice(0, 8)}-${selectedCandidate.product.id.slice(0, 8)}`,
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
              ? "AI furniture replacement is disabled pending approved editing provider verification."
              : "Could not retrieve replacement estimate.",
          ),
        );
        return;
      }
      setEstimate(payload as FurnitureReplacementEstimateResponse);
      setConfirmOpen(true);
    } catch {
      setErrorMsg("Unable to contact the replacement estimate endpoint.");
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
        setErrorMsg(
          extractError(payload, "Replacement request could not be accepted."),
        );
        return;
      }
      setActiveEdit(payload as FurnitureReplacementEditResponse);
    } catch {
      setConfirmOpen(false);
      setErrorMsg("Network error submitting replacement request.");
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
        setActiveEdit((await res.json()) as FurnitureReplacementEditResponse);
      }
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-3 rounded-xl border border-border bg-surface p-4">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border pb-2.5">
        <h3 className="type-label text-foreground">AI Furniture Replacement</h3>
        <Badge variant={replacementEnabled ? "neutral" : "warning"}>
          {replacementEnabled ? "Ready" : "Disabled"}
        </Badge>
      </div>

      {!replacementEnabled ? (
        <p className="type-caption text-muted-foreground">
          Live furniture replacement is disabled pending approved editing provider
          verification, AI processing image rights, and spending authorization.
        </p>
      ) : null}

      {selectedCandidate ? <ReplacementProductPreview candidate={selectedCandidate} /> : null}
      {noticeMsg ? <FormStatus tone="warning" title="Replacement unavailable" message={noticeMsg} /> : null}
      {errorMsg ? <FormError title="Replacement error" message={errorMsg} /> : null}

      <Button
        variant="primary"
        size="sm"
        fullWidth
        disabled={!canPrepare || !replacementEnabled || busy}
        onClick={() => void handleReviewEstimate()}
        className="rounded-[4px]"
      >
        {busy ? "Checking…" : "Review & Replace Furniture"}
      </Button>

      {activeEdit ? (
        <div className="space-y-3">
          <ReplacementProgressPanel
            edit={activeEdit}
            onCancel={() => void handleCancelEdit()}
            cancelling={busy}
          />
          {activeEdit.stage === "completed" || activeEdit.resulting_revision_id ? (
            <ReplacementResultComparison
              edit={activeEdit}
              onSelectResultRevision={onSelectResultRevision}
            />
          ) : null}
        </div>
      ) : null}

      <ReplacementConfirmationDialog
        open={confirmOpen}
        estimate={estimate}
        productName={selectedCandidate?.product.name ?? "selected product"}
        targetLabel={targetLabel}
        submitting={busy}
        onConfirm={(c) => void handleSubmit(c)}
        onClose={() => setConfirmOpen(false)}
      />
    </div>
  );
}
