"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { FormError } from "@/components/auth/form-error";
import { FormStatus } from "@/components/auth/form-status";
import { CustomizationAvailabilityNotice } from "@/components/designer/customization/customization-availability-notice";
import { CustomizationToolbar } from "@/components/designer/customization/customization-toolbar";
import { DesignHistoryPanel } from "@/components/designer/customization/history/design-history-panel";
import { UndoRedoToolbar } from "@/components/designer/customization/history/undo-redo-toolbar";
import { ColorCustomizationPanel } from "@/components/designer/customization/appearance/color-customization-panel";
import { FinishCustomizationPanel } from "@/components/designer/customization/appearance/finish-customization-panel";
import { MaterialCustomizationPanel } from "@/components/designer/customization/appearance/material-customization-panel";
import { TextureCustomizationPanel } from "@/components/designer/customization/appearance/texture-customization-panel";
import { AddFurniturePanel } from "@/components/designer/customization/edits/add-furniture-panel";
import { RemoveFurniturePanel } from "@/components/designer/customization/edits/remove-furniture-panel";
import { FurnitureSelectionCanvas } from "@/components/designer/customization/furniture-selection-canvas";
import { FurnitureSelectionToolbar } from "@/components/designer/customization/furniture-selection-toolbar";
import { FurnitureReplacementPanel } from "@/components/designer/customization/replacement/furniture-replacement-panel";
import {
  ReplacementProductPicker,
  type SelectedReplacementCandidate,
} from "@/components/designer/customization/replacement-product-picker";
import { SelectedFurniturePanel } from "@/components/designer/customization/selected-furniture-panel";
import { FurnitureObjectList } from "@/components/designer/shop/furniture-object-list";
import { MobileRecommendationDrawer } from "@/components/designer/shop/furniture-recommendation-panel";
import { Badge, Button, buttonVariants } from "@/components/ui";
import { getDesignImageUrl } from "@/lib/designer/api-client";
import {
  clampZoomScale,
  isSelectionStaleForRevision,
  MIN_ZOOM_SCALE,
  ZOOM_STEP,
} from "@/lib/designer/selection";
import { isSafePrivateImageUrl } from "@/lib/designer/validation";
import type { DesignComparisonPageData } from "@/types/comparison";
import {
  DEFAULT_UNAVAILABLE_OPERATIONS,
  type CustomizationSessionResponse,
  type DesignRevisionListResponse,
  type DesignRevisionResponse,
} from "@/types/customization";
import type { PlacementWarning } from "@/types/furniture-edits";
import {
  isEditableKeyboardTarget,
  type RevisionNavigationResult,
  type RevisionNavigationStateResponse,
  type RevisionTreeResponse,
} from "@/types/revision-history";
import type { NormalizedBoundingBox } from "@/types/furniture-recognition";
import type {
  DesignFurnitureRecommendationsResponse,
  FurnitureObjectRecommendationItem,
} from "@/types/furniture-recommendations";
import type {
  FurnitureSelectionValidationResponse,
  SelectionInteractionMode,
} from "@/types/selection";

export interface CustomizationWorkspaceProps {
  readonly data: DesignComparisonPageData;
}

function extractErrorMessage(payload: unknown, fallback: string): string {
  if (payload && typeof payload === "object" && "error" in payload) {
    const err = (payload as { error?: { message?: unknown } }).error;
    if (err && typeof err.message === "string" && err.message.trim()) {
      return err.message;
    }
  }
  return fallback;
}

/**
 * Interactive Room Customization & Furniture Selection Workspace (PART 14.1 + 14.2).
 *
 * - Reuses `FurnitureObjectList`, `MobileRecommendationDrawer`, and private signed image delivery.
 * - Keeps temporary selection state in page memory (zero browser storage).
 * - Never triggers paid AI recognition or image editing automatically.
 */
export function CustomizationWorkspace({ data }: CustomizationWorkspaceProps) {
  const [imageUrl, setImageUrl] = useState<string | null>(null);
  const [imageError, setImageError] = useState<string | null>(null);
  const [session, setSession] = useState<CustomizationSessionResponse | null>(null);
  const [revisions, setRevisions] = useState<ReadonlyArray<DesignRevisionResponse>>([]);
  const [revisionTree, setRevisionTree] = useState<RevisionTreeResponse | null>(null);
  const [navigationState, setNavigationState] =
    useState<RevisionNavigationStateResponse | null>(null);
  const [items, setItems] = useState<ReadonlyArray<FurnitureObjectRecommendationItem>>([]);
  const [sourceImageIdentity, setSourceImageIdentity] = useState<string | null>(null);
  const [recognitionNotice, setRecognitionNotice] = useState<string | null>(null);

  const [mode, setMode] = useState<SelectionInteractionMode>("select");
  const [zoom, setZoom] = useState(1);
  const [overlaysVisible, setOverlaysVisible] = useState(true);
  const [selectedObjectId, setSelectedObjectId] = useState<string | null>(null);
  const [manualBox, setManualBox] = useState<NormalizedBoundingBox | null>(null);
  const [selectionRevisionId, setSelectionRevisionId] = useState<string | null>(null);
  const [selectedCandidate, setSelectedCandidate] =
    useState<SelectedReplacementCandidate | null>(null);
  const [validationResult, setValidationResult] =
    useState<FurnitureSelectionValidationResponse | null>(null);
  const [validating, setValidating] = useState(false);
  const [mobileDrawerOpen, setMobileDrawerOpen] = useState(false);
  const [liveAnnouncement, setLiveAnnouncement] = useState("");

  const [backendNotice, setBackendNotice] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [activeToolTab, setActiveToolTab] = useState<"replace" | "add" | "remove" | "appearance">("replace");
  const [appearanceSubTab, setAppearanceSubTab] = useState<"color" | "material" | "texture" | "finish">("color");
  const [placementWarnings, setPlacementWarnings] = useState<ReadonlyArray<PlacementWarning>>([]);

  const validateTokenRef = useRef(0);

  // Load private signed generated image URL + optional existing recognition/recommendations.
  useEffect(() => {
    if (!data.backendConfigured) {
      return;
    }
    const controller = new AbortController();
    let cancelled = false;

    async function run() {
      try {
        const res = await getDesignImageUrl({
          projectId: data.projectId,
          roomId: data.roomId,
          designId: data.designId,
          signal: controller.signal,
        });
        if (!cancelled) {
          if (isSafePrivateImageUrl(res.signed_url)) {
            setImageError(null);
            setImageUrl(res.signed_url);
          } else {
            setImageError("Received an invalid signed URL for this design.");
          }
        }
      } catch {
        if (!cancelled && !controller.signal.aborted) {
          setImageError("Generated design preview is unavailable right now.");
        }
      }

      try {
        const recRes = await fetch(
          `/api/designer/designs/${encodeURIComponent(data.designId)}/furniture-recommendations?currency=INR&view=best_match`,
          { method: "GET", cache: "no-store", signal: controller.signal },
        );
        if (cancelled) return;
        if (recRes.ok) {
          const recBody =
            (await recRes.json()) as DesignFurnitureRecommendationsResponse;
          setItems(recBody.items);
          setSourceImageIdentity(recBody.source_image_identity);
          setRecognitionNotice(null);
        } else if (recRes.status === 503 || recRes.status === 404) {
          setItems([]);
          setRecognitionNotice(
            "Existing AI furniture recognition results are unavailable for this design. You can still draw a manual rectangular region without running AI.",
          );
        }
      } catch {
        if (!cancelled && !controller.signal.aborted) {
          setRecognitionNotice(
            "Could not load existing furniture recognition results.",
          );
        }
      }
    }

    void run();
    return () => {
      cancelled = true;
      controller.abort();
    };
  }, [data.backendConfigured, data.designId, data.projectId, data.roomId]);

  const currentRevision = useMemo(
    () => revisions.find((r) => r.id === session?.current_revision_id) ?? null,
    [revisions, session?.current_revision_id],
  );

  const selectedRecognizedItem = useMemo(
    () => items.find((i) => i.object.object_id === selectedObjectId) ?? null,
    [items, selectedObjectId],
  );

  const selectionIsStale = useMemo(
    () =>
      isSelectionStaleForRevision({
        selectionRevisionId,
        currentRevisionId: session?.current_revision_id ?? null,
        recognitionState: currentRevision?.recognition_state ?? null,
        selectionType: manualBox ? "manual_region" : "recognized_object",
      }),
    [currentRevision?.recognition_state, manualBox, selectionRevisionId, session?.current_revision_id],
  );

  const recommendedProducts = useMemo(
    () => selectedRecognizedItem?.matches.map((m) => m.product) ?? [],
    [selectedRecognizedItem],
  );

  const selectedEstimateIds = useMemo(
    () =>
      selectedObjectId && selectedCandidate
        ? new Set([selectedObjectId])
        : new Set<string>(),
    [selectedCandidate, selectedObjectId],
  );

  const handleSelectObject = useCallback(
    (objectId: string) => {
      setManualBox(null);
      setMode("select");
      setSelectedObjectId(objectId);
      setSelectedCandidate(null);
      setValidationResult(null);
      setSelectionRevisionId(session?.current_revision_id ?? null);
      const found = items.find((i) => i.object.object_id === objectId);
      if (found) {
        setLiveAnnouncement(`Selected recognized object: ${found.object.object_label}.`);
      }
    },
    [items, session?.current_revision_id],
  );

  const handleChangeManualBox = useCallback(
    (box: NormalizedBoundingBox | null) => {
      setManualBox(box);
      setValidationResult(null);
      setPlacementWarnings([]);
      if (box) {
        setSelectedObjectId(null);
        setSelectedCandidate(null);
        setSelectionRevisionId(session?.current_revision_id ?? null);
        setLiveAnnouncement("Updated user-defined manual rectangular region.");
      }
    },
    [session?.current_revision_id],
  );

  const loadRevisions = useCallback(async (sessionId: string) => {
    const [revRes, treeRes, navRes] = await Promise.all([
      fetch(
        `/api/designer/customization-sessions/${encodeURIComponent(sessionId)}/revisions`,
        { method: "GET", cache: "no-store" },
      ),
      fetch(
        `/api/designer/customization-sessions/${encodeURIComponent(sessionId)}/revision-tree`,
        { method: "GET", cache: "no-store" },
      ),
      fetch(
        `/api/designer/customization-sessions/${encodeURIComponent(sessionId)}/navigation-state`,
        { method: "GET", cache: "no-store" },
      ),
    ]);
    if (revRes.ok) {
      const body = (await revRes.json()) as DesignRevisionListResponse;
      setRevisions(body.items);
    }
    if (treeRes.ok) {
      setRevisionTree((await treeRes.json()) as RevisionTreeResponse);
    }
    if (navRes.ok) {
      setNavigationState((await navRes.json()) as RevisionNavigationStateResponse);
    }
  }, []);

  const clearSelectionForRevisionChange = useCallback((nextRevisionId: string | null) => {
    setSelectedObjectId(null);
    setManualBox(null);
    setSelectedCandidate(null);
    setValidationResult(null);
    setPlacementWarnings([]);
    setSelectionRevisionId(nextRevisionId);
  }, []);

  const handleUndo = useCallback(async () => {
    if (!session || session.status !== "active" || !navigationState?.undo_available || busy) return;
    setBusy(true);
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const res = await fetch(
        `/api/designer/customization-sessions/${encodeURIComponent(session.id)}/undo`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          cache: "no-store",
          body: JSON.stringify({ expected_version: session.version }),
        },
      );
      const payload = (await res.json().catch(() => null)) as unknown;
      if (!res.ok) {
        setErrorMsg(extractErrorMessage(payload, "Undo could not be completed."));
        return;
      }
      const result = payload as RevisionNavigationResult;
      setSession(result.session);
      setNavigationState(result.navigation_state);
      clearSelectionForRevisionChange(result.session.current_revision_id);
      setStatusMsg("Undid to previous revision (zero AI credits used).");
      setLiveAnnouncement("Undid to previous design revision.");
      await loadRevisions(result.session.id);
    } catch {
      setErrorMsg("Network error while undoing revision.");
    } finally {
      setBusy(false);
    }
  }, [busy, clearSelectionForRevisionChange, loadRevisions, navigationState?.undo_available, session]);

  const handleRedo = useCallback(
    async (targetRevisionId?: string) => {
      if (!session || session.status !== "active" || !navigationState?.redo_available || busy) return;
      setBusy(true);
      setErrorMsg(null);
      setStatusMsg(null);
      try {
        const res = await fetch(
          `/api/designer/customization-sessions/${encodeURIComponent(session.id)}/redo`,
          {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            cache: "no-store",
            body: JSON.stringify({
              expected_version: session.version,
              target_revision_id: targetRevisionId ?? null,
            }),
          },
        );
        const payload = (await res.json().catch(() => null)) as unknown;
        if (!res.ok) {
          setErrorMsg(extractErrorMessage(payload, "Redo could not be completed."));
          return;
        }
        const result = payload as RevisionNavigationResult;
        setSession(result.session);
        setNavigationState(result.navigation_state);
        clearSelectionForRevisionChange(result.session.current_revision_id);
        setStatusMsg("Redid to child revision (zero AI credits used).");
        setLiveAnnouncement("Redid to next design revision.");
        await loadRevisions(result.session.id);
      } catch {
        setErrorMsg("Network error while redoing revision.");
      } finally {
        setBusy(false);
      }
    },
    [busy, clearSelectionForRevisionChange, loadRevisions, navigationState?.redo_available, session],
  );

  // Accessible keyboard shortcuts strictly skipping editable text controls.
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (isEditableKeyboardTarget(event.target)) return;
      if (!(event.ctrlKey || event.metaKey)) return;
      const key = event.key.toLowerCase();
      if (key === "z" && !event.shiftKey) {
        if (navigationState?.undo_available && session?.status === "active" && !busy) {
          event.preventDefault();
          void handleUndo();
        }
      } else if ((key === "z" && event.shiftKey) || (key === "y" && !event.metaKey)) {
        if (
          navigationState?.redo_available &&
          !navigationState.redo_ambiguous &&
          session?.status === "active" &&
          !busy
        ) {
          event.preventDefault();
          void handleRedo(navigationState.redo_target_revision_id ?? undefined);
        }
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [busy, handleRedo, handleUndo, navigationState, session?.status]);

  const handleStartOrOpenSession = async () => {
    setBusy(true);
    setErrorMsg(null);
    setStatusMsg(null);
    setBackendNotice(null);
    try {
      const res = await fetch(
        `/api/designer/designs/${encodeURIComponent(data.designId)}/customization-sessions`,
        { method: "POST", cache: "no-store" },
      );
      const payload = (await res.json().catch(() => null)) as unknown;
      if (res.status === 503) {
        setBackendNotice(
          extractErrorMessage(
            payload,
            "Room customization sessions are unavailable pending live database migration execution.",
          ),
        );
        return;
      }
      if (!res.ok) {
        setErrorMsg(extractErrorMessage(payload, "Unable to initialize customization session."));
        return;
      }
      const created = payload as CustomizationSessionResponse;
      setSession(created);
      setSelectionRevisionId(created.current_revision_id);
      setStatusMsg(
        created.reused_existing_session
          ? "Reopened existing active customization session."
          : "Created customization session with immutable Revision 1.",
      );
      await loadRevisions(created.id);
    } catch {
      setErrorMsg("Unable to contact the customization backend.");
    } finally {
      setBusy(false);
    }
  };

  const handleSelectRevision = async (revisionId: string) => {
    if (!session) return;
    setBusy(true);
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const res = await fetch(
        `/api/designer/customization-sessions/${encodeURIComponent(session.id)}/current-revision`,
        {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          cache: "no-store",
          body: JSON.stringify({
            revision_id: revisionId,
            expected_version: session.version,
          }),
        },
      );
      const payload = (await res.json().catch(() => null)) as unknown;
      if (!res.ok) {
        setErrorMsg(
          extractErrorMessage(
            payload,
            res.status === 409
              ? "Session changed concurrently. Reload revisions and retry."
              : "Could not switch active revision.",
          ),
        );
        return;
      }
      const updated = payload as CustomizationSessionResponse;
      setSession(updated);
      // Clear stale selections on revision switch.
      setSelectedObjectId(null);
      setManualBox(null);
      setSelectedCandidate(null);
      setValidationResult(null);
      setPlacementWarnings([]);
      setSelectionRevisionId(updated.current_revision_id);
      setStatusMsg("Active revision updated; previous selections cleared to prevent stale coordinates.");
      await loadRevisions(updated.id);
    } catch {
      setErrorMsg("Network error while switching revision.");
    } finally {
      setBusy(false);
    }
  };

  const handleArchiveSession = async () => {
    if (!session) return;
    setBusy(true);
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const res = await fetch(
        `/api/designer/customization-sessions/${encodeURIComponent(session.id)}/archive`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          cache: "no-store",
          body: JSON.stringify({ expected_version: session.version }),
        },
      );
      const payload = (await res.json().catch(() => null)) as unknown;
      if (!res.ok) {
        setErrorMsg(extractErrorMessage(payload, "Could not archive customization session."));
        return;
      }
      setSession(payload as CustomizationSessionResponse);
      setStatusMsg("Session archived. Original design and revisions remain preserved.");
    } catch {
      setErrorMsg("Network error while archiving session.");
    } finally {
      setBusy(false);
    }
  };

  const handleValidateSelection = async () => {
    if (!session || !session.current_revision_id) return;
    if (!selectedRecognizedItem && !manualBox) return;

    const token = validateTokenRef.current + 1;
    validateTokenRef.current = token;
    setValidating(true);
    setErrorMsg(null);
    try {
      const res = await fetch(
        `/api/designer/customization-sessions/${encodeURIComponent(session.id)}/selection/validate`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          cache: "no-store",
          body: JSON.stringify({
            source_revision_id: session.current_revision_id,
            generated_design_id: currentRevision?.generated_design_id ?? data.designId,
            source_image_identity: sourceImageIdentity ?? `design-${data.designId.slice(0, 12)}`,
            selection_type: manualBox ? "manual_region" : "recognized_object",
            recognized_object_id: manualBox ? null : selectedRecognizedItem?.object.object_id ?? null,
            normalized_bounding_box: manualBox ?? selectedRecognizedItem?.object.bounding_box ?? null,
            selected_product_id: selectedCandidate?.product.id ?? null,
            selected_variant_id: selectedCandidate?.variantId ?? null,
            selected_reference_image_id: selectedCandidate?.referenceImageId ?? null,
          }),
        },
      );
      if (validateTokenRef.current !== token) return;
      const payload = (await res.json().catch(() => null)) as unknown;
      if (!res.ok) {
        setValidationResult(null);
        setErrorMsg(
          extractErrorMessage(
            payload,
            res.status === 503
              ? "Selection validation is unavailable pending live database and catalogue wiring."
              : "Selection context failed validation.",
          ),
        );
        return;
      }
      setValidationResult(payload as FurnitureSelectionValidationResponse);
    } catch {
      if (validateTokenRef.current === token) {
        setErrorMsg("Unable to reach the selection validation endpoint.");
      }
    } finally {
      if (validateTokenRef.current === token) {
        setValidating(false);
      }
    }
  };

  const backHref = `/projects/${data.projectId}/rooms/${data.roomId}/designs/${data.designId}`;
  const operations = session?.operation_availability ?? DEFAULT_UNAVAILABLE_OPERATIONS;
  const canValidateOnServer = Boolean(session && session.status === "active" && session.current_revision_id);

  const effectiveTargetLabel = manualBox
    ? "Manual region"
    : selectedRecognizedItem?.object.object_label ?? "Selected item";
  const effectiveSourceImageIdentity =
    sourceImageIdentity ?? `design-${data.designId.slice(0, 12)}`;
  const toolTabs: ReadonlyArray<{ readonly id: "replace" | "add" | "remove" | "appearance"; readonly label: string }> = [
    { id: "replace", label: "Replace" },
    { id: "add", label: "Add" },
    { id: "remove", label: "Remove" },
    { id: "appearance", label: "Appearance" },
  ];
  const appearanceTabs: ReadonlyArray<{ readonly id: "color" | "material" | "texture" | "finish"; readonly label: string }> = [
    { id: "color", label: "Color" },
    { id: "material", label: "Material" },
    { id: "texture", label: "Texture" },
    { id: "finish", label: "Finish" },
  ];

  const handleToolTabKeyDown = (event: React.KeyboardEvent<HTMLDivElement>) => {
    const idx = toolTabs.findIndex((t) => t.id === activeToolTab);
    if (event.key === "ArrowRight") {
      event.preventDefault();
      setActiveToolTab(toolTabs[(idx + 1) % toolTabs.length]!.id);
    } else if (event.key === "ArrowLeft") {
      event.preventDefault();
      setActiveToolTab(toolTabs[(idx - 1 + toolTabs.length) % toolTabs.length]!.id);
    }
  };

  const rightPanelContent = (
    <div className="space-y-4">
      <div
        role="tablist"
        aria-label="Room customization tools"
        onKeyDown={handleToolTabKeyDown}
        className="grid grid-cols-4 gap-1 rounded-lg border border-border bg-secondary/45 p-1"
      >
        {toolTabs.map((tab) => {
          const selected = activeToolTab === tab.id;
          return (
            <button
              key={tab.id}
              id={`cust-tab-${tab.id}`}
              type="button"
              role="tab"
              aria-selected={selected}
              aria-controls={`cust-panel-${tab.id}`}
              tabIndex={selected ? 0 : -1}
              onClick={() => setActiveToolTab(tab.id)}
              className={`rounded-[4px] px-2 py-1.5 font-sans text-xs font-medium transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring ${
                selected
                  ? "bg-surface text-foreground shadow-sm"
                  : "text-muted-foreground hover:text-foreground"
              }`}
            >
              {tab.label}
            </button>
          );
        })}
      </div>

      {activeToolTab === "replace" ? (
        <div id="cust-panel-replace" role="tabpanel" aria-labelledby="cust-tab-replace" className="space-y-4">
          <SelectedFurniturePanel
            recognizedItem={selectedRecognizedItem}
            manualBox={manualBox}
            operations={operations}
            validationResult={validationResult}
            validating={validating}
            canValidateOnServer={canValidateOnServer}
            isStale={selectionIsStale}
            onChangeManualBox={handleChangeManualBox}
            onValidateSelection={() => void handleValidateSelection()}
          />
          <ReplacementProductPicker
            recommendedProducts={recommendedProducts}
            selectedCandidate={selectedCandidate}
            onSelectCandidate={(cand) => {
              setSelectedCandidate(cand);
              setValidationResult(null);
            }}
          />
          <FurnitureReplacementPanel
            sessionId={session?.id ?? null}
            sourceRevisionId={session?.current_revision_id ?? null}
            targetLabel={effectiveTargetLabel}
            validationResult={validationResult}
            selectedCandidate={selectedCandidate}
            manualBox={manualBox}
            replacementEnabled={operations.some(
              (op) => op.operation_type === "replace_furniture" && op.enabled,
            )}
            onSelectResultRevision={(revId) => void handleSelectRevision(revId)}
          />
        </div>
      ) : null}

      {activeToolTab === "add" ? (
        <div id="cust-panel-add" role="tabpanel" aria-labelledby="cust-tab-add" className="space-y-4">
          <AddFurniturePanel
            sessionId={session?.id ?? null}
            sourceRevisionId={session?.current_revision_id ?? null}
            sourceImageIdentity={effectiveSourceImageIdentity}
            placementBox={manualBox}
            selectedCandidate={selectedCandidate}
            additionEnabled={operations.some(
              (op) => op.operation_type === "add_furniture" && op.enabled,
            )}
            onPlacementWarningsChange={setPlacementWarnings}
            onSelectResultRevision={(revId) => void handleSelectRevision(revId)}
          />
          <ReplacementProductPicker
            recommendedProducts={recommendedProducts}
            selectedCandidate={selectedCandidate}
            onSelectCandidate={(cand) => {
              setSelectedCandidate(cand);
              setValidationResult(null);
            }}
          />
        </div>
      ) : null}

      {activeToolTab === "remove" ? (
        <div id="cust-panel-remove" role="tabpanel" aria-labelledby="cust-tab-remove" className="space-y-4">
          <SelectedFurniturePanel
            recognizedItem={selectedRecognizedItem}
            manualBox={manualBox}
            operations={operations}
            validationResult={validationResult}
            validating={validating}
            canValidateOnServer={canValidateOnServer}
            isStale={selectionIsStale}
            onChangeManualBox={handleChangeManualBox}
            onValidateSelection={() => void handleValidateSelection()}
          />
          <RemoveFurniturePanel
            sessionId={session?.id ?? null}
            sourceRevisionId={session?.current_revision_id ?? null}
            targetLabel={effectiveTargetLabel}
            validationResult={validationResult}
            manualBox={manualBox}
            removalEnabled={operations.some(
              (op) => op.operation_type === "remove_furniture" && op.enabled,
            )}
            onSelectResultRevision={(revId) => void handleSelectRevision(revId)}
          />
        </div>
      ) : null}

      {activeToolTab === "appearance" ? (
        <div id="cust-panel-appearance" role="tabpanel" aria-labelledby="cust-tab-appearance" className="space-y-4">
          <SelectedFurniturePanel
            recognizedItem={selectedRecognizedItem}
            manualBox={manualBox}
            operations={operations}
            validationResult={validationResult}
            validating={validating}
            canValidateOnServer={canValidateOnServer}
            isStale={selectionIsStale}
            onChangeManualBox={handleChangeManualBox}
            onValidateSelection={() => void handleValidateSelection()}
          />
          <div
            role="tablist"
            aria-label="Appearance customization type"
            className="grid grid-cols-4 gap-1 rounded-lg border border-border bg-secondary/35 p-1"
          >
            {appearanceTabs.map((sub) => {
              const selected = appearanceSubTab === sub.id;
              return (
                <button
                  key={sub.id}
                  id={`app-tab-${sub.id}`}
                  type="button"
                  role="tab"
                  aria-selected={selected}
                  aria-controls={`app-panel-${sub.id}`}
                  onClick={() => setAppearanceSubTab(sub.id)}
                  className={`rounded-[4px] px-2 py-1 text-[11px] font-medium focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring ${
                    selected
                      ? "bg-surface text-foreground shadow-sm"
                      : "text-muted-foreground hover:text-foreground"
                  }`}
                >
                  {sub.label}
                </button>
              );
            })}
          </div>
          {appearanceSubTab === "color" ? (
            <div id="app-panel-color" role="tabpanel" aria-labelledby="app-tab-color">
              <ColorCustomizationPanel
                sessionId={session?.id ?? null}
                sourceRevisionId={session?.current_revision_id ?? null}
                targetLabel={effectiveTargetLabel}
                validationResult={validationResult}
                manualBox={manualBox}
                enabled={operations.some((op) => op.operation_type === "change_color" && op.enabled)}
                onSelectResultRevision={(revId) => void handleSelectRevision(revId)}
              />
            </div>
          ) : null}
          {appearanceSubTab === "material" ? (
            <div id="app-panel-material" role="tabpanel" aria-labelledby="app-tab-material">
              <MaterialCustomizationPanel
                sessionId={session?.id ?? null}
                sourceRevisionId={session?.current_revision_id ?? null}
                targetLabel={effectiveTargetLabel}
                validationResult={validationResult}
                manualBox={manualBox}
                enabled={operations.some((op) => op.operation_type === "change_material" && op.enabled)}
                onSelectResultRevision={(revId) => void handleSelectRevision(revId)}
              />
            </div>
          ) : null}
          {appearanceSubTab === "texture" ? (
            <div id="app-panel-texture" role="tabpanel" aria-labelledby="app-tab-texture">
              <TextureCustomizationPanel
                sessionId={session?.id ?? null}
                sourceRevisionId={session?.current_revision_id ?? null}
                targetLabel={effectiveTargetLabel}
                validationResult={validationResult}
                manualBox={manualBox}
                enabled={operations.some((op) => op.operation_type === "change_texture" && op.enabled)}
                onSelectResultRevision={(revId) => void handleSelectRevision(revId)}
              />
            </div>
          ) : null}
          {appearanceSubTab === "finish" ? (
            <div id="app-panel-finish" role="tabpanel" aria-labelledby="app-tab-finish">
              <FinishCustomizationPanel
                sessionId={session?.id ?? null}
                sourceRevisionId={session?.current_revision_id ?? null}
                targetLabel={effectiveTargetLabel}
                validationResult={validationResult}
                manualBox={manualBox}
                enabled={operations.some((op) => op.operation_type === "change_finish" && op.enabled)}
                onSelectResultRevision={(revId) => void handleSelectRevision(revId)}
              />
            </div>
          ) : null}
        </div>
      ) : null}
    </div>
  );

  return (
    <div className="space-y-5">
      <div className="sr-only" role="status" aria-live="polite" aria-atomic="true">
        {liveAnnouncement}
      </div>

      <header className="space-y-3 border-b border-border pb-4">
        <div className="flex flex-wrap items-center gap-3 text-xs text-muted-foreground">
          <Link
            href={backHref}
            className="rounded-sm font-medium text-primary underline-offset-4 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
          >
            ← Back to Design
          </Link>
          <Link
            href={`/projects/${data.projectId}/rooms/${data.roomId}/budget`}
            className="rounded-sm font-medium text-primary underline-offset-4 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
          >
            Room Budget Planner →
          </Link>
        </div>
        <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-end">
          <div className="space-y-1">
            <p className="type-label text-primary">{data.projectTitle}</p>
            <h1 className="type-h1 text-foreground">
              Customize {data.roomName}
            </h1>
            <p className="type-body-sm text-muted-foreground">
              Select AI-recognized objects or draw a manual rectangular region
              to prepare validated customization context (zero paid AI calls).
            </p>
          </div>
          <Badge variant={session?.status === "archived" ? "warning" : "neutral"}>
            {session ? `Session: ${session.status} (v${session.version})` : "No active session"}
          </Badge>
        </div>
      </header>

      <CustomizationAvailabilityNotice
        backendUnavailableMessage={
          !data.backendConfigured
            ? "RUUMIVO_API_BASE_URL is not configured in this environment. Private design images and customization sessions cannot be loaded until the backend is connected."
            : backendNotice
        }
      />

      {recognitionNotice ? (
        <FormStatus tone="info" title="Recognition unavailable" message={recognitionNotice} />
      ) : null}
      {errorMsg ? <FormError title="Action failed" message={errorMsg} /> : null}
      {statusMsg ? <FormStatus tone="info" title="Session updated" message={statusMsg} /> : null}

      <UndoRedoToolbar
        navigationState={navigationState}
        busy={busy}
        sessionArchived={session?.status === "archived"}
        onUndo={() => void handleUndo()}
        onRedo={(targetId) => void handleRedo(targetId)}
      />

      <FurnitureSelectionToolbar
        mode={mode}
        zoom={zoom}
        overlaysVisible={overlaysVisible}
        hasManualRegion={manualBox !== null}
        revisionNumber={currentRevision?.revision_number ?? null}
        recognizedCount={items.length}
        onChangeMode={setMode}
        onZoomIn={() => setZoom((z) => clampZoomScale(z + ZOOM_STEP))}
        onZoomOut={() =>
          setZoom((z) => {
            const next = clampZoomScale(z - ZOOM_STEP);
            if (next <= MIN_ZOOM_SCALE && mode === "pan") setMode("select");
            return next;
          })
        }
        onResetZoom={() => {
          setZoom(MIN_ZOOM_SCALE);
          if (mode === "pan") setMode("select");
        }}
        onToggleOverlays={() => setOverlaysVisible((v) => !v)}
        onClearManualRegion={() => handleChangeManualBox(null)}
      />

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        <aside className="order-2 lg:order-1 lg:col-span-3">
          <FurnitureObjectList
            items={items}
            selectedObjectId={selectedObjectId}
            selectedEstimateIds={selectedEstimateIds}
            onSelectObject={handleSelectObject}
            collapsibleOnMobile
          />
          {items.length === 0 ? (
            <div className="rounded-xl border border-dashed border-border bg-background/50 p-4 text-center">
              <p className="type-caption text-muted-foreground">
                No recognized furniture items loaded for this revision. Switch to
                &ldquo;Draw Region&rdquo; to mark a rectangular area manually.
              </p>
            </div>
          ) : null}
        </aside>

        <div className="order-1 space-y-3 lg:order-2 lg:col-span-5">
          <FurnitureSelectionCanvas
            imageUrl={imageUrl}
            alt={`Current generated design image for ${data.roomName}`}
            naturalWidth={null}
            naturalHeight={null}
            imageError={imageError}
            zoom={zoom}
            mode={mode}
            overlaysVisible={overlaysVisible}
            items={items}
            selectedObjectId={selectedObjectId}
            manualBox={manualBox}
            placementGuideBox={activeToolTab === "add" ? manualBox : null}
            placementWarnings={activeToolTab === "add" ? placementWarnings : []}
            onSelectObject={handleSelectObject}
            onChangeManualBox={handleChangeManualBox}
            onImageError={() => setImageUrl(null)}
          />
          <div className="lg:hidden">
            <Button
              variant="secondary"
              size="sm"
              fullWidth
              onClick={() => setMobileDrawerOpen(true)}
              className="rounded-[4px]"
            >
              Open Selection & Replacement Details
            </Button>
          </div>
        </div>

        <aside className="order-3 hidden lg:col-span-4 lg:block">
          {rightPanelContent}
        </aside>
      </div>

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        <div className="space-y-3 rounded-xl border border-border bg-surface p-4 lg:col-span-4">
          <h2 className="type-label text-foreground">Session Controls</h2>
          <p className="type-caption text-muted-foreground">
            Starting sessions, browsing revisions, and validating selection
            context never initiate paid AI requests.
          </p>
          <div className="flex flex-wrap gap-2">
            <Button
              variant="primary"
              size="sm"
              disabled={!data.backendConfigured || busy}
              onClick={() => void handleStartOrOpenSession()}
              className="rounded-[4px]"
            >
              {busy ? "Working…" : session ? "Refresh Session" : "Start Customization Session"}
            </Button>
            {session && session.status === "active" ? (
              <Button
                variant="outline"
                size="sm"
                disabled={busy}
                onClick={() => void handleArchiveSession()}
                className="rounded-[4px]"
              >
                Archive Session
              </Button>
            ) : null}
            <Link
              href={backHref}
              className={buttonVariants({
                variant: "outline",
                size: "sm",
                className: "rounded-[4px]",
              })}
            >
              Back to Design
            </Link>
          </div>
        </div>

        <div className="lg:col-span-8">
          <DesignHistoryPanel
            revisions={revisions}
            revisionTree={revisionTree}
            currentRevisionId={session?.current_revision_id ?? null}
            sessionArchived={session?.status === "archived"}
            busy={busy}
            signedImageUrl={imageUrl}
            onSelectRevision={(id) => void handleSelectRevision(id)}
          />
        </div>
      </div>

      <CustomizationToolbar operations={operations} />

      <MobileRecommendationDrawer
        open={mobileDrawerOpen}
        onClose={() => setMobileDrawerOpen(false)}
        title="Selection & Replacement"
      >
        {rightPanelContent}
      </MobileRecommendationDrawer>
    </div>
  );
}
