"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { FormError } from "@/components/auth/form-error";
import { FormStatus } from "@/components/auth/form-status";
import { AIProcessingConsent } from "@/components/designer/ai-processing-consent";
import { BudgetConfiguration } from "@/components/designer/budget-configuration";
import { ColorPaletteSelector } from "@/components/designer/color-palette-selector";
import { DesignNotesField } from "@/components/designer/design-notes-field";
import { DesignerHeader } from "@/components/designer/designer-header";
import { FurniturePreferences } from "@/components/designer/furniture-preferences";
import { GenerateDesignButton } from "@/components/designer/generate-design-button";
import { GeneratedDesignPreview } from "@/components/designer/generated-design-preview";
import { GenerationProgressPanel } from "@/components/designer/generation-progress-panel";
import { GenerationSummary } from "@/components/designer/generation-summary";
import { InteriorStyleSelector } from "@/components/designer/interior-style-selector";
import { QuotaUsageCard } from "@/components/designer/quota-usage-card";
import { RecentGenerationHistory } from "@/components/designer/recent-generation-history";
import { RedesignIntensitySelector } from "@/components/designer/redesign-intensity-selector";
import { RoomPhotoPanel } from "@/components/designer/room-photo-panel";
import { RoomTypeSelector } from "@/components/designer/room-type-selector";
import { ThemeSelector } from "@/components/designer/theme-selector";
import { useGenerationPolling } from "@/components/designer/use-generation-polling";
import { VariationConfiguration } from "@/components/designer/variation-configuration";
import { VariationGallery } from "@/components/designer/variation-gallery";
import { Card } from "@/components/ui";
import {
  cancelGeneration,
  DesignerApiClientError,
  listGenerations,
  listRoomDesigns,
  submitGeneration,
} from "@/lib/designer/api-client";
import { CURATED_COLOR_PALETTES } from "@/lib/designer/constants";
import {
  readStoredActiveGenerationId,
  writeStoredActiveGenerationId,
} from "@/lib/designer/session-recovery";
import { getDesignerErrorPresentation } from "@/lib/designer/status-presentation";
import {
  buildValidatedGenerationPayload,
  computeCanonicalPayloadSignature,
  createIdempotencyKey,
  isTerminalJobStatus,
  validateBudgetInputs,
  validateDesignNotes,
  validatePreserveReplaceLists,
} from "@/lib/designer/validation";
import type {
  ColorPalettePreference,
  DesignerCurrency,
  DesignerPageData,
  DesignerStyleOption,
  GeneratedDesignListResponse,
  GenerationListResponse,
  GenerationStatusResponse,
  RedesignIntensity,
  RoomType,
  VariationMode,
} from "@/types/designer";
import type { UserQuotaSummaryResponse } from "@/types/ai-cost";

export interface DesignerWorkspaceProps {
  readonly data: DesignerPageData;
}

/**
 * Interactive authenticated AI Room Designer workspace integrating room photo management,
 * validated preference configuration, explicit DPDP consent, durable idempotent submission,
 * bounded status polling, refresh recovery, cancellation, private design preview, and history.
 */
export function DesignerWorkspace({ data }: DesignerWorkspaceProps) {
  const isArchived = data.project.status === "archived";

  const initialActiveStyleId =
    data.room.preferredStyleId &&
    data.activeStyles.some((s) => s.id === data.room.preferredStyleId)
      ? data.room.preferredStyleId
      : null;

  const [savedRoomType, setSavedRoomType] = useState<RoomType>(
    data.room.roomType,
  );
  const [hasRoomPhoto, setHasRoomPhoto] = useState(data.room.hasOriginalImage);
  const [selectedStyleId, setSelectedStyleId] = useState<string | null>(
    initialActiveStyleId,
  );
  const [variationMode, setVariationMode] = useState<VariationMode>("single");
  const [variationCount, setVariationCount] = useState<number>(2);
  const [selectedVariationStyleIds, setSelectedVariationStyleIds] = useState<
    ReadonlyArray<string>
  >(initialActiveStyleId ? [initialActiveStyleId] : []);
  const [colorPalette, setColorPalette] =
    useState<ColorPalettePreference | null>(null);
  const [selectedPalettePresetId, setSelectedPalettePresetId] = useState<
    string | null
  >(null);
  const [budgetMin, setBudgetMin] = useState(data.room.budgetMin ?? "");
  const [budgetMax, setBudgetMax] = useState(data.room.budgetMax ?? "");
  const [currency, setCurrency] = useState<DesignerCurrency>(
    data.room.currency ?? data.userPreferredCurrency,
  );
  const [redesignIntensity, setRedesignIntensity] =
    useState<RedesignIntensity>("balanced_makeover");
  const [itemsToPreserve, setItemsToPreserve] = useState<
    ReadonlyArray<string>
  >([]);
  const [itemsToReplace, setItemsToReplace] = useState<ReadonlyArray<string>>(
    [],
  );
  const [designNotes, setDesignNotes] = useState(data.room.designNotes ?? "");
  const [consentConfirmed, setConsentConfirmed] = useState(false);

  const [submitAttempted, setSubmitAttempted] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<{
    readonly title: string;
    readonly message: string;
    readonly uncertain?: boolean;
  } | null>(null);
  const [dispatchNotice, setDispatchNotice] = useState<string | null>(null);
  const [sessionExpired, setSessionExpired] = useState(false);

  const [activeGenerationId, setActiveGenerationId] = useState<string | null>(
    () => {
      const serverActive = data.initialGenerations?.items.find(
        (item) => !isTerminalJobStatus(item.status),
      );
      return serverActive?.generation_id ?? null;
    },
  );
  const [selectedDesignId, setSelectedDesignId] = useState<string | null>(
    () => {
      const firstAvail = data.initialDesigns?.items.find(
        (item) => item.availability_status === "available",
      );
      return firstAvail?.design_id ?? null;
    },
  );

  const [history, setHistory] = useState<GenerationListResponse | null>(
    data.initialGenerations,
  );
  const [designs, setDesigns] = useState<GeneratedDesignListResponse | null>(
    data.initialDesigns,
  );
  const [isHistoryLoading, setIsHistoryLoading] = useState(false);
  const [historyError, setHistoryError] = useState<string | null>(
    data.initialBackendError,
  );

  const [showCancelDialog, setShowCancelDialog] = useState(false);
  const [isCancelling, setIsCancelling] = useState(false);
  const [cancelError, setCancelError] = useState<string | null>(null);
  const [quotaSummary, setQuotaSummary] =
    useState<UserQuotaSummaryResponse | null>(null);
  const [quotaUnavailableMsg, setQuotaUnavailableMsg] = useState<string | null>(
    null,
  );

  const submitLockRef = useRef(false);
  const idempotencyRef = useRef<{
    signature: string;
    key: string;
  } | null>(null);

  const stylesById = useMemo(() => {
    const map = new Map<string, DesignerStyleOption>();
    for (const style of data.activeStyles) {
      map.set(style.id, style);
    }
    if (data.historicalSavedStyle) {
      map.set(data.historicalSavedStyle.id, data.historicalSavedStyle);
    }
    return map;
  }, [data.activeStyles, data.historicalSavedStyle]);

  const activeStyleIds = useMemo(
    () => new Set(data.activeStyles.map((s) => s.id)),
    [data.activeStyles],
  );
  const selectedVariationStyles = useMemo(
    () =>
      selectedVariationStyleIds
        .map((id) => stylesById.get(id))
        .filter((s): s is DesignerStyleOption => Boolean(s)),
    [selectedVariationStyleIds, stylesById],
  );

  const selectedStyle = selectedStyleId
    ? (stylesById.get(selectedStyleId) ?? null)
    : null;
  const savedStyle = data.room.preferredStyleId
    ? (stylesById.get(data.room.preferredStyleId) ?? null)
    : null;

  const selectedPaletteName = useMemo(() => {
    if (!selectedPalettePresetId) {
      return null;
    }
    return (
      CURATED_COLOR_PALETTES.find((p) => p.id === selectedPalettePresetId)
        ?.name ?? null
    );
  }, [selectedPalettePresetId]);

  // Recover active non-sensitive generation ID after browser refresh without SSR hydration mismatch.
  useEffect(() => {
    if (!data.backendConfigured || activeGenerationId) {
      return;
    }
    const stored = readStoredActiveGenerationId(
      data.project.id,
      data.room.id,
    );
    if (!stored) {
      return;
    }
    let cancelled = false;
    queueMicrotask(() => {
      if (!cancelled) {
        setActiveGenerationId(stored);
      }
    });
    return () => {
      cancelled = true;
    };
  }, [activeGenerationId, data.backendConfigured, data.project.id, data.room.id]);

  // Fetch user-only quota summary when backend is configured; never invent allowances offline.
  useEffect(() => {
    if (!data.backendConfigured || sessionExpired) {
      return;
    }
    const controller = new AbortController();
    void (async () => {
      try {
        const res = await fetch("/api/designer/quotas", {
          method: "GET",
          credentials: "same-origin",
          cache: "no-store",
          signal: controller.signal,
        });
        if (controller.signal.aborted) {
          return;
        }
        if (res.status === 401) {
          setSessionExpired(true);
          return;
        }
        if (!res.ok) {
          setQuotaUnavailableMsg(
            "Quota details are temporarily unavailable from the backend.",
          );
          return;
        }
        const json = (await res.json()) as UserQuotaSummaryResponse;
        setQuotaSummary(json);
        setQuotaUnavailableMsg(null);
      } catch {
        if (!controller.signal.aborted) {
          setQuotaUnavailableMsg(
            "Quota details could not be loaded right now.",
          );
        }
      }
    })();
    return () => {
      controller.abort();
    };
  }, [data.backendConfigured, sessionExpired]);

  const handleSessionExpired = useCallback(() => {
    setSessionExpired(true);
    setSelectedDesignId(null);
  }, []);

  const refreshHistoryAndDesigns = useCallback(
    async (page = 1) => {
      if (!data.backendConfigured || sessionExpired) {
        return;
      }
      setIsHistoryLoading(true);
      setHistoryError(null);
      try {
        const [gensRes, designsRes] = await Promise.all([
          listGenerations({
            projectId: data.project.id,
            roomId: data.room.id,
            page,
            limit: 10,
          }),
          listRoomDesigns({
            projectId: data.project.id,
            roomId: data.room.id,
            page: 1,
            limit: 10,
          }),
        ]);
        setHistory(gensRes);
        setDesigns(designsRes);
      } catch (error) {
        if (
          error instanceof DesignerApiClientError &&
          error.details.status === 401
        ) {
          handleSessionExpired();
          return;
        }
        setHistoryError(
          error instanceof DesignerApiClientError
            ? error.details.message
            : "Could not refresh room generation history.",
        );
      } finally {
        setIsHistoryLoading(false);
      }
    },
    [data.backendConfigured, data.project.id, data.room.id, handleSessionExpired, sessionExpired],
  );

  const handleTerminalStatus = useCallback(
    (terminalStatus: GenerationStatusResponse) => {
      writeStoredActiveGenerationId(data.project.id, data.room.id, null);
      if (
        terminalStatus.status === "succeeded" &&
        terminalStatus.design_availability === "available" &&
        terminalStatus.available_design_ids[0]
      ) {
        setSelectedDesignId(terminalStatus.available_design_ids[0]);
      }
      void refreshHistoryAndDesigns(history?.pagination.page ?? 1);
    },
    [data.project.id, data.room.id, history?.pagination.page, refreshHistoryAndDesigns],
  );

  const polling = useGenerationPolling({
    projectId: data.project.id,
    roomId: data.room.id,
    generationId: activeGenerationId,
    enabled: Boolean(
      activeGenerationId && data.backendConfigured && !sessionExpired,
    ),
    onTerminalStatus: handleTerminalStatus,
    onSessionExpired: handleSessionExpired,
  });

  // Live validation feedback
  const budgetValidation = useMemo(
    () => validateBudgetInputs({ budgetMin, budgetMax, currency }),
    [budgetMax, budgetMin, currency],
  );
  const preserveReplaceValidation = useMemo(
    () => validatePreserveReplaceLists(itemsToPreserve, itemsToReplace),
    [itemsToPreserve, itemsToReplace],
  );
  const notesValidation = useMemo(
    () => validateDesignNotes(designNotes),
    [designNotes],
  );

  const hasActiveNonTerminalJob = Boolean(
    polling.status && !isTerminalJobStatus(polling.status.status),
  );

  const controlsDisabled =
    isArchived || sessionExpired || isSubmitting || hasActiveNonTerminalJob;

  const generateDisabledReason = (() => {
    if (sessionExpired) return "Sign in again to continue.";
    if (isArchived) return "Archived projects are read-only.";
    if (!data.backendConfigured)
      return "AI backend (RUUMIVO_API_BASE_URL) is not configured yet.";
    if (!hasRoomPhoto) return "Upload a room photograph to continue.";
    if (variationMode === "different_styles") {
      if (selectedVariationStyleIds.length !== variationCount) {
        return `Select ${variationCount} distinct active interior styles.`;
      }
    } else if (!selectedStyle || !selectedStyle.isActive) {
      return "Select an active interior style.";
    }
    if (hasActiveNonTerminalJob)
      return "Wait for the current generation to finish or cancel it first.";
    if (!consentConfirmed)
      return "Confirm AI photograph processing consent before generating.";
    return null;
  })();

  const handleSubmitGeneration = async () => {
    if (submitLockRef.current || isSubmitting) {
      return;
    }

    setSubmitAttempted(true);
    setSubmitError(null);
    setDispatchNotice(null);

    if (
      sessionExpired ||
      isArchived ||
      !data.backendConfigured ||
      !hasRoomPhoto ||
      hasActiveNonTerminalJob
    ) {
      return;
    }

    const validated = buildValidatedGenerationPayload({
      selectedStyleId,
      selectedStyleIsActive: Boolean(selectedStyle?.isActive),
      variationMode,
      variationCount: variationMode === "single" ? 1 : variationCount,
      selectedStyleIds: selectedVariationStyleIds,
      activeStyleIds,
      colorPalette,
      budgetMin,
      budgetMax,
      currency,
      redesignIntensity,
      itemsToPreserve,
      itemsToReplace,
      designNotes,
      consentConfirmed,
      consentPolicyVersion: data.consentPolicyVersion,
    });

    if (!validated.ok) {
      return;
    }

    const signature = computeCanonicalPayloadSignature(validated.payload);
    if (!idempotencyRef.current || idempotencyRef.current.signature !== signature) {
      idempotencyRef.current = {
        signature,
        key: createIdempotencyKey(),
      };
    }

    submitLockRef.current = true;
    setIsSubmitting(true);

    try {
      const submitted = await submitGeneration({
        projectId: data.project.id,
        roomId: data.room.id,
        payload: validated.payload,
        idempotencyKey: idempotencyRef.current.key,
      });

      writeStoredActiveGenerationId(
        data.project.id,
        data.room.id,
        submitted.generation_id,
      );
      setActiveGenerationId(submitted.generation_id);
      setCancelError(null);

      if (submitted.dispatch_state !== "enqueued") {
        setDispatchNotice(
          "Your request was saved durably, though queue dispatch is delayed. It will remain recoverable without creating duplicate requests.",
        );
      }

      // Reset idempotency key after confirmed 202 acceptance so future distinct runs generate fresh keys.
      idempotencyRef.current = null;
      void refreshHistoryAndDesigns(1);
    } catch (error) {
      if (error instanceof DesignerApiClientError) {
        if (error.details.status === 401) {
          handleSessionExpired();
          return;
        }
        const presentation = getDesignerErrorPresentation(
          error.details.code,
          error.details.message,
        );
        if (error.details.uncertainNetworkOutcome) {
          // Keep the SAME idempotency key so a deliberate user retry deduplicates safely.
          setSubmitError({
            title: "Submission outcome uncertain",
            message:
              "We could not confirm whether the server accepted your request. Retry only with the same settings so your idempotency key prevents duplicate generation requests.",
            uncertain: true,
          });
        } else {
          if (error.details.code === "IDEMPOTENCY_CONFLICT") {
            idempotencyRef.current = null;
          }
          setSubmitError({
            title: presentation.title,
            message: presentation.message,
          });
        }
      } else {
        setSubmitError({
          title: "Submission failed",
          message:
            "A network error prevented confirmation. Keep your current settings before retrying so your idempotency key prevents duplicates.",
          uncertain: true,
        });
      }
    } finally {
      submitLockRef.current = false;
      setIsSubmitting(false);
    }
  };

  const handleConfirmCancel = async () => {
    if (!activeGenerationId || isCancelling) {
      return;
    }
    setIsCancelling(true);
    setCancelError(null);

    try {
      const updated = await cancelGeneration({
        projectId: data.project.id,
        roomId: data.room.id,
        generationId: activeGenerationId,
      });
      setShowCancelDialog(false);
      polling.applyStatusSnapshot(updated);
      void refreshHistoryAndDesigns(history?.pagination.page ?? 1);
    } catch (error) {
      setShowCancelDialog(false);
      if (error instanceof DesignerApiClientError) {
        if (error.details.status === 401) {
          handleSessionExpired();
          return;
        }
        if (error.details.status === 409) {
          setCancelError(
            "This generation already reached a terminal state before cancellation arrived. Refreshing status.",
          );
          polling.refreshNow();
          return;
        }
        setCancelError(error.details.message);
      } else {
        setCancelError("Could not request cancellation right now.");
      }
    } finally {
      setIsCancelling(false);
    }
  };

  const handleResumeGeneration = (generationId: string) => {
    writeStoredActiveGenerationId(data.project.id, data.room.id, generationId);
    setActiveGenerationId(generationId);
    setCancelError(null);
    setDispatchNotice(null);
  };

  return (
    <div className="space-y-8">
      <DesignerHeader
        project={data.project}
        room={{ ...data.room, roomType: savedRoomType }}
        savedStyle={savedStyle}
        backendConfigured={data.backendConfigured}
      />

      {sessionExpired ? (
        <FormError
          title="Session expired"
          message="Your authenticated session has expired. Private image previews have been cleared. Refresh this page or sign in again to continue."
        />
      ) : null}

      <div className="grid items-start gap-6 lg:grid-cols-12">
        {/* Left column: Original photograph & room type context */}
        <div className="space-y-6 lg:col-span-5">
          <RoomPhotoPanel
            projectId={data.project.id}
            roomId={data.room.id}
            roomName={data.room.name}
            hasInitialPhoto={data.room.hasOriginalImage}
            initialImage={data.initialRoomImage}
            readOnly={isArchived || sessionExpired}
            backendConfigured={data.backendConfigured}
            onPhotoStateChanged={(exists) => setHasRoomPhoto(exists)}
            onSessionExpired={handleSessionExpired}
          />

          <Card padding="md" elevation="sm" className="bg-surface">
            <RoomTypeSelector
              projectId={data.project.id}
              roomId={data.room.id}
              savedRoomType={savedRoomType}
              disabled={isArchived || sessionExpired || hasActiveNonTerminalJob}
              backendConfigured={data.backendConfigured}
              onRoomTypeSaved={(nextType) => setSavedRoomType(nextType)}
              onSessionExpired={handleSessionExpired}
            />
          </Card>
        </div>

        {/* Right column: Design configuration, summary, consent & submit */}
        <Card
          padding="lg"
          elevation="sm"
          className="space-y-8 bg-surface lg:col-span-7"
        >
          {variationMode !== "different_styles" ? (
            <InteriorStyleSelector
              activeStyles={data.activeStyles}
              historicalSavedStyle={data.historicalSavedStyle}
              stylesLoadError={data.stylesLoadError}
              selectedStyleId={selectedStyleId}
              disabled={controlsDisabled}
              fieldError={
                submitAttempted && (!selectedStyle || !selectedStyle.isActive)
                  ? "Select an active interior style to continue."
                  : undefined
              }
              onSelectStyle={(styleId) => {
                setSelectedStyleId(styleId);
                setSubmitError(null);
              }}
            />
          ) : null}

          <div className={variationMode !== "different_styles" ? "border-t border-border pt-6" : ""}>
            <VariationConfiguration
              mode={variationMode}
              count={variationCount}
              activeStyles={data.activeStyles}
              selectedStyleIds={selectedVariationStyleIds}
              disabled={controlsDisabled}
              fieldError={
                submitAttempted &&
                variationMode === "different_styles" &&
                selectedVariationStyleIds.length !== variationCount
                  ? `Select exactly ${variationCount} distinct active interior styles.`
                  : undefined
              }
              onChangeMode={(nextMode) => {
                setVariationMode(nextMode);
                if (nextMode === "different_styles" && variationCount < 2) {
                  setVariationCount(2);
                }
                if (
                  nextMode === "different_styles" &&
                  selectedVariationStyleIds.length === 0 &&
                  selectedStyleId
                ) {
                  setSelectedVariationStyleIds([selectedStyleId]);
                }
                setSubmitError(null);
              }}
              onChangeCount={(nextCount) => {
                setVariationCount(nextCount);
                if (selectedVariationStyleIds.length > nextCount) {
                  setSelectedVariationStyleIds(
                    selectedVariationStyleIds.slice(0, nextCount),
                  );
                }
                setSubmitError(null);
              }}
              onToggleMultiStyle={(styleId) => {
                setSelectedVariationStyleIds((prev) => {
                  if (prev.includes(styleId)) {
                    return prev.filter((id) => id !== styleId);
                  }
                  if (prev.length >= variationCount) {
                    return prev;
                  }
                  return [...prev, styleId];
                });
                setSubmitError(null);
              }}
            />
          </div>

          <div className="border-t border-border pt-6">
            <ThemeSelector />
          </div>

          <div className="border-t border-border pt-6">
            <ColorPaletteSelector
              value={colorPalette}
              selectedPresetId={selectedPalettePresetId}
              disabled={controlsDisabled}
              onChange={(nextPalette, presetId) => {
                setColorPalette(nextPalette);
                setSelectedPalettePresetId(presetId);
              }}
            />
          </div>

          <div className="border-t border-border pt-6">
            <BudgetConfiguration
              budgetMin={budgetMin}
              budgetMax={budgetMax}
              currency={currency}
              disabled={controlsDisabled}
              minError={budgetValidation.minError}
              maxError={budgetValidation.maxError}
              currencyError={budgetValidation.currencyError}
              onChangeMin={setBudgetMin}
              onChangeMax={setBudgetMax}
              onChangeCurrency={setCurrency}
            />
          </div>

          <div className="border-t border-border pt-6">
            <RedesignIntensitySelector
              value={redesignIntensity}
              disabled={controlsDisabled}
              onChange={setRedesignIntensity}
            />
          </div>

          <div className="border-t border-border pt-6">
            <FurniturePreferences
              itemsToPreserve={itemsToPreserve}
              itemsToReplace={itemsToReplace}
              disabled={controlsDisabled}
              conflictErrors={preserveReplaceValidation.errors}
              onChangePreserve={setItemsToPreserve}
              onChangeReplace={setItemsToReplace}
            />
          </div>

          <div className="border-t border-border pt-6">
            <DesignNotesField
              value={designNotes}
              disabled={controlsDisabled}
              error={notesValidation.error}
              onChange={setDesignNotes}
            />
          </div>

          <div className="space-y-4 border-t border-border pt-6">
            <GenerationSummary
              roomName={data.room.name}
              roomType={savedRoomType}
              selectedStyle={selectedStyle}
              variationMode={variationMode}
              variationCount={variationCount}
              selectedVariationStyles={selectedVariationStyles}
              colorPalette={colorPalette}
              selectedPaletteName={selectedPaletteName}
              budgetMin={budgetMin}
              budgetMax={budgetMax}
              currency={currency}
              redesignIntensity={redesignIntensity}
            />

            <QuotaUsageCard
              quota={quotaSummary}
              requestedCount={variationMode === "single" ? 1 : variationCount}
              unavailableMessage={quotaUnavailableMsg}
            />

            <AIProcessingConsent
              checked={consentConfirmed}
              policyVersion={data.consentPolicyVersion}
              disabled={controlsDisabled}
              error={
                submitAttempted && !consentConfirmed
                  ? "Confirm AI photograph processing consent before generating."
                  : undefined
              }
              onChange={(checked) => setConsentConfirmed(checked)}
            />

            {submitError ? (
              submitError.uncertain ? (
                <FormStatus
                  tone="warning"
                  title={submitError.title}
                  message={submitError.message}
                />
              ) : (
                <FormError
                  title={submitError.title}
                  message={submitError.message}
                />
              )
            ) : null}

            <GenerateDesignButton
              disabled={Boolean(generateDisabledReason)}
              isSubmitting={isSubmitting}
              disabledReason={generateDisabledReason}
              label={
                submitError?.uncertain
                  ? "Retry Same Request Safely"
                  : "Generate My Design"
              }
              onClick={() => void handleSubmitGeneration()}
            />
          </div>
        </Card>
      </div>

      {/* Results & workflow monitoring */}
      <section aria-label="Generation status and results" className="space-y-6">
        {polling.status ? (
          <GenerationProgressPanel
            status={polling.status}
            isPolling={polling.isPolling}
            pollError={polling.pollError}
            announcement={polling.announcement}
            isCancelling={isCancelling}
            showCancelDialog={showCancelDialog}
            cancelError={cancelError}
            dispatchNotice={dispatchNotice}
            onOpenCancelDialog={() => setShowCancelDialog(true)}
            onCloseCancelDialog={() => setShowCancelDialog(false)}
            onConfirmCancel={() => void handleConfirmCancel()}
            onRefresh={polling.refreshNow}
            onViewAvailableDesign={(designId) => setSelectedDesignId(designId)}
          />
        ) : activeGenerationId && data.backendConfigured && !sessionExpired ? (
          <Card padding="md" elevation="sm" className="bg-surface">
            <FormStatus
              tone={polling.pollError ? "warning" : "info"}
              title={
                polling.pollError
                  ? "Checking generation status"
                  : "Restoring active generation status..."
              }
              message={
                polling.pollError ??
                "Fetching the latest durable status from the backend."
              }
            />
          </Card>
        ) : null}

        {polling.status?.variations &&
        polling.status.variations.length > 0 &&
        data.backendConfigured &&
        !sessionExpired ? (
          <VariationGallery
            projectId={data.project.id}
            roomId={data.room.id}
            roomName={data.room.name}
            variations={polling.status.variations}
            selectedDesignId={selectedDesignId}
            onSelectPreferredDesign={(designId) => setSelectedDesignId(designId)}
            onSessionExpired={handleSessionExpired}
          />
        ) : null}

        {selectedDesignId && data.backendConfigured && !sessionExpired ? (
          <GeneratedDesignPreview
            projectId={data.project.id}
            roomId={data.room.id}
            roomName={data.room.name}
            designId={selectedDesignId}
            onSessionExpired={handleSessionExpired}
          />
        ) : null}

        <RecentGenerationHistory
          history={history}
          availableDesigns={designs?.items ?? []}
          stylesById={stylesById}
          activeGenerationId={activeGenerationId}
          isLoading={isHistoryLoading}
          errorMessage={historyError}
          backendConfigured={data.backendConfigured}
          onResumeGeneration={handleResumeGeneration}
          onViewDesign={(designId) => setSelectedDesignId(designId)}
          onChangePage={(nextPage) => void refreshHistoryAndDesigns(nextPage)}
          onRefresh={() =>
            void refreshHistoryAndDesigns(history?.pagination.page ?? 1)
          }
        />
      </section>
    </div>
  );
}
