"use client";

import { useEffect, useState } from "react";
import { FormError } from "@/components/auth/form-error";
import { FormStatus } from "@/components/auth/form-status";
import { CustomizationProgressPanel } from "@/components/designer/customization/edits/customization-progress-panel";
import { DesignEditResultComparison } from "@/components/designer/customization/edits/design-edit-result-comparison";
import { FurnitureEditConfirmationDialog } from "@/components/designer/customization/edits/furniture-edit-confirmation-dialog";
import type { SelectedReplacementCandidate } from "@/components/designer/customization/replacement-product-picker";
import { ReplacementProductPreview } from "@/components/designer/customization/replacement/replacement-product-preview";
import { Badge, Button } from "@/components/ui";
import type {
  FurnitureEditEstimateResponse,
  FurnitureEditResponse,
  OrientationPreference,
  PlacementWarning,
  RelativeSizePreference,
} from "@/types/furniture-edits";
import type { NormalizedBoundingBox } from "@/types/furniture-recognition";

export interface AddFurniturePanelProps {
  readonly sessionId: string | null;
  readonly sourceRevisionId: string | null;
  readonly sourceImageIdentity: string;
  readonly placementBox: NormalizedBoundingBox | null;
  readonly selectedCandidate: SelectedReplacementCandidate | null;
  readonly additionEnabled: boolean;
  readonly onPlacementWarningsChange: (warnings: ReadonlyArray<PlacementWarning>) => void;
  readonly onSelectResultRevision: (revisionId: string) => void;
}

function extractError(payload: unknown, fallback: string): string {
  if (payload && typeof payload === "object" && "error" in payload) {
    const err = (payload as { error?: { message?: unknown } }).error;
    if (err && typeof err.message === "string" && err.message.trim()) return err.message;
  }
  return fallback;
}

const SIZE_OPTIONS: ReadonlyArray<{ readonly value: RelativeSizePreference; readonly label: string }> = [
  { value: "auto", label: "Auto (match context)" },
  { value: "compact", label: "Compact" },
  { value: "standard", label: "Standard" },
  { value: "generous", label: "Generous" },
];

const ORIENTATION_OPTIONS: ReadonlyArray<{ readonly value: OrientationPreference; readonly label: string }> = [
  { value: "auto", label: "Auto" },
  { value: "front", label: "Front-facing" },
  { value: "angled_left", label: "Angled left" },
  { value: "angled_right", label: "Angled right" },
  { value: "facing_center", label: "Facing room center" },
  { value: "against_wall", label: "Against wall" },
];

/**
 * AI Furniture Addition control panel (PART 14.4).
 * Stays fail-closed until approved editing providers, AI processing rights, and live DB wiring exist.
 * Placement guides are image-based only — never physically scaled previews.
 */
export function AddFurniturePanel({
  sessionId,
  sourceRevisionId,
  sourceImageIdentity,
  placementBox,
  selectedCandidate,
  additionEnabled,
  onPlacementWarningsChange,
  onSelectResultRevision,
}: AddFurniturePanelProps) {
  const [relativeSize, setRelativeSize] = useState<RelativeSizePreference>("auto");
  const [orientation, setOrientation] = useState<OrientationPreference>("auto");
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
      placementBox &&
      selectedCandidate?.referenceImageId,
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
    if (!sessionId || !sourceRevisionId || !placementBox || !selectedCandidate?.referenceImageId) {
      return null;
    }
    return {
      operation_type: "add_furniture" as const,
      customization_session_id: sessionId,
      source_revision_id: sourceRevisionId,
      source_image_identity: sourceImageIdentity,
      placement_region: placementBox,
      product_id: selectedCandidate.product.id,
      variant_id: selectedCandidate.variantId,
      reference_image_id: selectedCandidate.referenceImageId,
      relative_size_preference: relativeSize,
      orientation_preference: orientation,
      user_notes: userNotes.trim() || null,
      idempotency_key: `add-${sourceRevisionId.slice(0, 8)}-${selectedCandidate.product.id.slice(0, 8)}`,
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
              ? "AI furniture addition is disabled pending approved editing provider verification."
              : "Could not retrieve addition estimate.",
          ),
        );
        return;
      }
      const est = payload as FurnitureEditEstimateResponse;
      setEstimate(est);
      onPlacementWarningsChange(est.placement_warnings);
      setConfirmOpen(true);
    } catch {
      setErrorMsg("Unable to contact the addition estimate endpoint.");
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
        setErrorMsg(extractError(payload, "Addition request could not be accepted."));
        return;
      }
      setActiveEdit(payload as FurnitureEditResponse);
    } catch {
      setConfirmOpen(false);
      setErrorMsg("Network error submitting addition request.");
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
        <h3 className="type-label text-foreground">AI Furniture Addition</h3>
        <Badge variant={additionEnabled ? "neutral" : "warning"}>
          {additionEnabled ? "Ready" : "Disabled"}
        </Badge>
      </div>

      {!additionEnabled ? (
        <p className="type-caption text-muted-foreground">
          Live furniture addition is disabled pending approved editing provider
          verification, AI processing image rights, and spending authorization.
        </p>
      ) : null}

      <p className="type-caption text-muted-foreground">
        1. Choose a catalogue product and approved reference image below.{" "}
        2. Use &ldquo;Draw Region&rdquo; on the image to place a guide box (not to scale).
      </p>

      {selectedCandidate ? <ReplacementProductPreview candidate={selectedCandidate} /> : null}

      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
        <label className="space-y-1 text-xs">
          <span className="font-medium text-foreground">Relative size</span>
          <select
            value={relativeSize}
            onChange={(e) => setRelativeSize(e.target.value as RelativeSizePreference)}
            className="w-full rounded-[4px] border border-border bg-background px-2 py-1.5 text-xs text-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
          >
            {SIZE_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
        </label>
        <label className="space-y-1 text-xs">
          <span className="font-medium text-foreground">Orientation</span>
          <select
            value={orientation}
            onChange={(e) => setOrientation(e.target.value as OrientationPreference)}
            className="w-full rounded-[4px] border border-border bg-background px-2 py-1.5 text-xs text-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
          >
            {ORIENTATION_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
        </label>
      </div>

      <label className="block space-y-1 text-xs">
        <span className="font-medium text-foreground">Optional placement instructions</span>
        <textarea
          rows={2}
          maxLength={300}
          value={userNotes}
          onChange={(e) => setUserNotes(e.target.value)}
          placeholder="e.g., tuck chair slightly beside the window corner"
          className="w-full rounded-[4px] border border-border bg-background px-2.5 py-1.5 text-xs text-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
        />
      </label>

      {!placementBox ? (
        <FormStatus
          tone="info"
          title="Placement guide needed"
          message="Switch to Draw Region mode above the canvas and drag a proposed rectangular region (image-based guide only, not physical fit)."
        />
      ) : null}

      {noticeMsg ? <FormStatus tone="warning" title="Addition unavailable" message={noticeMsg} /> : null}
      {errorMsg ? <FormError title="Addition error" message={errorMsg} /> : null}

      <Button
        variant="primary"
        size="sm"
        fullWidth
        disabled={!canPrepare || !additionEnabled || busy}
        onClick={() => void handleReviewEstimate()}
        className="rounded-[4px]"
      >
        {busy ? "Checking…" : "Review & Add Furniture"}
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
        operationType="add_furniture"
        estimate={estimate}
        targetLabel="proposed region"
        productName={selectedCandidate?.product.name}
        submitting={busy}
        onConfirm={(consent) => void handleSubmit(consent)}
        onClose={() => setConfirmOpen(false)}
      />
    </div>
  );
}
