"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { FormError } from "@/components/auth/form-error";
import { FormStatus } from "@/components/auth/form-status";
import { ProductPreviewDialog } from "@/components/catalogue/product-preview-dialog";
import { DesignFurnishingSummary } from "@/components/designer/shop/design-furnishing-summary";
import { FurnitureObjectList } from "@/components/designer/shop/furniture-object-list";
import {
  FurnitureRecommendationPanel,
  MobileRecommendationDrawer,
} from "@/components/designer/shop/furniture-recommendation-panel";
import { InteractiveDesignImage } from "@/components/designer/shop/interactive-design-image";
import { Badge, Button } from "@/components/ui";
import {
  getRecognitionStatusLabel,
  isBudgetFilterValid,
  normalizeBudgetFilterInput,
} from "@/lib/designer/furniture-recognition";
import { parseSelectedObjectParam } from "@/lib/designer/hotspots";
import type {
  FurnitureRecognitionRunResponse,
  RankedFurnitureMatch,
} from "@/types/furniture-recognition";
import type {
  DesignFurnishingSummaryResponse,
  DesignFurnitureRecommendationsResponse,
  FurnitureObjectRecommendationItem,
  FurnitureSelectionItemInput,
  RecommendationView,
} from "@/types/furniture-recommendations";
import type {
  PublicProductCard,
  SupportedPublicCurrency,
} from "@/types/public-catalogue";

export interface ShopYourDesignSectionProps {
  readonly designId: string;
  readonly generatedImageUrl: string | null;
  readonly generatedImageAlt: string;
  readonly generatedWidth: number | null;
  readonly generatedHeight: number | null;
  readonly generatedLoadError: string | null;
  readonly isRefreshingGenerated: boolean;
  readonly onGeneratedImageError: () => void;
  readonly onRefreshGeneratedImage: () => void;
  readonly onSessionExpired: () => void;
}

type DiscoveryState =
  | { readonly kind: "loading" }
  | { readonly kind: "disabled"; readonly message: string }
  | { readonly kind: "error"; readonly message: string }
  | {
      readonly kind: "recognition_pending";
      readonly run: FurnitureRecognitionRunResponse;
    }
  | {
      readonly kind: "ready";
      readonly data: DesignFurnitureRecommendationsResponse;
    };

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
 * Interactive "Shop Your Design" workspace for authorized AI-generated room designs (PART 13.13).
 *
 * - Reuses existing private signed generated image delivery from `usePrivateComparisonImages`.
 * - Synchronizes hotspot markers, accessible object list, and `?object=<id>` URL query param.
 * - Uses AbortController + monotonic request tokens so stale responses never overwrite selections.
 * - Stores ZERO private design images, signed URLs, or recognition payloads in browser storage.
 * - Never triggers paid vision recognition automatically when opening the page.
 */
export function ShopYourDesignSection({
  designId,
  generatedImageUrl,
  generatedImageAlt,
  generatedWidth,
  generatedHeight,
  generatedLoadError,
  isRefreshingGenerated,
  onGeneratedImageError,
  onRefreshGeneratedImage,
  onSessionExpired,
}: ShopYourDesignSectionProps) {
  const [state, setState] = useState<DiscoveryState>({ kind: "loading" });
  const [selectedObjectId, setSelectedObjectId] = useState<string | null>(null);
  const [activeView, setActiveView] = useState<RecommendationView>("best_match");
  const [itemOverride, setItemOverride] =
    useState<FurnitureObjectRecommendationItem | null>(null);
  const [loadingView, setLoadingView] = useState(false);

  const [hotspotsVisible, setHotspotsVisible] = useState(true);
  const [mobileDrawerOpen, setMobileDrawerOpen] = useState(false);

  const [currency, setCurrency] = useState<SupportedPublicCurrency>("INR");
  const [budgetInput, setBudgetInput] = useState("");
  const [reloadNonce, setReloadNonce] = useState(0);

  const [selections, setSelections] = useState<
    Record<string, FurnitureSelectionItemInput>
  >({});
  const [summary, setSummary] =
    useState<DesignFurnishingSummaryResponse | null>(null);
  const [isEstimating, setIsEstimating] = useState(false);
  const [estimateError, setEstimateError] = useState<string | null>(null);

  const [consentChecked, setConsentChecked] = useState(false);
  const [actionBusy, setActionBusy] = useState(false);
  const [isRefreshingMatches, setIsRefreshingMatches] = useState(false);
  const [notice, setNotice] = useState<{
    readonly tone: "info" | "warning" | "error";
    readonly title: string;
    readonly message: string;
  } | null>(null);
  const [liveAnnouncement, setLiveAnnouncement] = useState("");

  const [previewProduct, setPreviewProduct] =
    useState<PublicProductCard | null>(null);
  const previewTriggerRef = useRef<HTMLButtonElement | null>(null);

  const recTokenRef = useRef(0);
  const viewTokenRef = useRef(0);
  const estimateTokenRef = useRef(0);
  const onExpiredRef = useRef(onSessionExpired);

  useEffect(() => {
    onExpiredRef.current = onSessionExpired;
  }, [onSessionExpired]);

  const handleClosePreview = useCallback(() => {
    setPreviewProduct(null);
    const trigger = previewTriggerRef.current;
    if (trigger) {
      queueMicrotask(() => trigger.focus());
    }
  }, []);

  const syncUrlObjectParam = useCallback((objectId: string | null) => {
    if (typeof window === "undefined") {
      return;
    }
    try {
      const url = new URL(window.location.href);
      if (objectId) {
        url.searchParams.set("object", objectId);
      } else {
        url.searchParams.delete("object");
      }
      window.history.replaceState(null, "", url.pathname + url.search + url.hash);
    } catch {
      // Non-fatal in constrained environments.
    }
  }, []);

  const handleSelectObject = useCallback(
    (objectId: string, openDrawerOnMobile = true) => {
      setSelectedObjectId(objectId);
      setActiveView("best_match");
      setItemOverride(null);
      syncUrlObjectParam(objectId);
      if (state.kind === "ready") {
        const found = state.data.items.find(
          (i) => i.object.object_id === objectId,
        );
        if (found) {
          setLiveAnnouncement(
            `Selected ${found.object.object_label}. ${
              found.has_suitable_match
                ? `${found.matches.length} similar catalogue alternatives available.`
                : "No eligible catalogue matches yet."
            }`,
          );
        }
      }
      if (
        openDrawerOnMobile &&
        typeof window !== "undefined" &&
        window.matchMedia("(max-width: 1023px)").matches
      ) {
        setMobileDrawerOpen(true);
      }
    },
    [state, syncUrlObjectParam],
  );

  // Load recommendations (or fall back honestly to recognition status when disabled / not started).
  useEffect(() => {
    const token = recTokenRef.current + 1;
    recTokenRef.current = token;
    const controller = new AbortController();
    let cancelled = false;

    const load = async () => {
      setState({ kind: "loading" });
      setItemOverride(null);
      try {
        const qs = new URLSearchParams({ currency, view: "best_match" });
        const normBudget = normalizeBudgetFilterInput(budgetInput);
        if (normBudget !== null) {
          qs.set("max_budget", normBudget);
        }

        const res = await fetch(
          `/api/designer/designs/${encodeURIComponent(designId)}/furniture-recommendations?${qs.toString()}`,
          { method: "GET", cache: "no-store", signal: controller.signal },
        );
        if (cancelled || recTokenRef.current !== token) return;
        if (res.status === 401) {
          onExpiredRef.current();
          return;
        }
        const payload = (await res.json().catch(() => null)) as unknown;

        if (res.status === 404) {
          // Check recognition run status without triggering paid recognition.
          const runRes = await fetch(
            `/api/designer/designs/${encodeURIComponent(designId)}/furniture-recognition`,
            { method: "GET", cache: "no-store", signal: controller.signal },
          );
          if (cancelled || recTokenRef.current !== token) return;
          if (runRes.ok) {
            const run = (await runRes.json()) as FurnitureRecognitionRunResponse;
            setState({ kind: "recognition_pending", run });
            return;
          }
        }

        if (res.status === 503) {
          setState({
            kind: "disabled",
            message: extractErrorMessage(
              payload,
              "Shop Your Design is currently disabled pending recognition provider approval, live catalogue database wiring, and spending authorization.",
            ),
          });
          return;
        }
        if (!res.ok) {
          setState({
            kind: "error",
            message: extractErrorMessage(
              payload,
              "Unable to load furniture recommendations right now.",
            ),
          });
          return;
        }

        const data = payload as DesignFurnitureRecommendationsResponse;
        setState({ kind: "ready", data });

        const urlObj =
          typeof window !== "undefined"
            ? parseSelectedObjectParam(
                new URLSearchParams(window.location.search).get("object"),
              )
            : null;
        setSelectedObjectId((prev) => {
          const preferred = urlObj ?? prev;
          if (preferred && data.items.some((i) => i.object.object_id === preferred)) {
            return preferred;
          }
          return data.items[0]?.object.object_id ?? null;
        });
      } catch {
        if (
          !cancelled &&
          !controller.signal.aborted &&
          recTokenRef.current === token
        ) {
          setState({
            kind: "error",
            message: "Unable to reach the furniture recommendation service.",
          });
        }
      }
    };

    void load();
    return () => {
      cancelled = true;
      controller.abort();
    };
    // Intentionally excludes raw budgetInput typing; reloadNonce triggers explicit refresh.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [designId, currency, reloadNonce]);

  // Fetch per-object view cleanly with monotonic token guard.
  const handleChangeView = useCallback(
    async (view: RecommendationView) => {
      if (!selectedObjectId || view === activeView) {
        return;
      }
      setActiveView(view);
      const token = viewTokenRef.current + 1;
      viewTokenRef.current = token;
      setLoadingView(true);
      try {
        const qs = new URLSearchParams({ currency, view });
        const normBudget = normalizeBudgetFilterInput(budgetInput);
        if (normBudget !== null) {
          qs.set("max_budget", normBudget);
        }
        const res = await fetch(
          `/api/designer/designs/${encodeURIComponent(designId)}/furniture-objects/${encodeURIComponent(selectedObjectId)}/recommendations?${qs.toString()}`,
          { method: "GET", cache: "no-store" },
        );
        if (viewTokenRef.current !== token) return;
        if (res.status === 401) {
          onExpiredRef.current();
          return;
        }
        if (res.ok) {
          const item = (await res.json()) as FurnitureObjectRecommendationItem;
          setItemOverride(item);
        }
      } catch {
        // Keep existing visible list on transient error.
      } finally {
        if (viewTokenRef.current === token) {
          setLoadingView(false);
        }
      }
    },
    [activeView, budgetInput, currency, designId, selectedObjectId],
  );

  // Server-calculated Decimal subtotal whenever selections/currency/budget change.
  const selectionList = useMemo(() => Object.values(selections), [selections]);
  useEffect(() => {
    if (state.kind !== "ready" || selectionList.length === 0) {
      return;
    }

    const token = estimateTokenRef.current + 1;
    estimateTokenRef.current = token;
    const controller = new AbortController();

    const estimate = async () => {
      setIsEstimating(true);
      setEstimateError(null);
      try {
        const normBudget = normalizeBudgetFilterInput(budgetInput);
        const res = await fetch(
          `/api/designer/designs/${encodeURIComponent(designId)}/furniture-summary/estimate`,
          {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            cache: "no-store",
            signal: controller.signal,
            body: JSON.stringify({
              currency,
              max_budget: normBudget,
              selections: selectionList,
            }),
          },
        );
        if (estimateTokenRef.current !== token) return;
        if (res.status === 401) {
          onExpiredRef.current();
          return;
        }
        const payload = (await res.json().catch(() => null)) as unknown;
        if (!res.ok) {
          setEstimateError(
            extractErrorMessage(
              payload,
              "Unable to verify furnishing subtotal right now.",
            ),
          );
          return;
        }
        setSummary(payload as DesignFurnishingSummaryResponse);
      } catch {
        if (
          !controller.signal.aborted &&
          estimateTokenRef.current === token
        ) {
          setEstimateError("Unable to reach the subtotal estimation service.");
        }
      } finally {
        if (estimateTokenRef.current === token) {
          setIsEstimating(false);
        }
      }
    };

    void estimate();
    return () => {
      controller.abort();
    };
  }, [budgetInput, currency, designId, selectionList, state.kind]);

  const handleToggleEstimateSelection = useCallback(
    (objectId: string, match: RankedFurnitureMatch) => {
      setSelections((prev) => {
        const existing = prev[objectId];
        const isSame =
          existing &&
          existing.product_id === match.product.id &&
          existing.variant_id === match.variant_id &&
          (existing.retailer_offer_id ?? null) ===
            (match.retailer_offer_id ?? null);
        if (isSame) {
          const next = { ...prev };
          delete next[objectId];
          setLiveAnnouncement(`Removed ${match.product.name} from estimate.`);
          return next;
        }
        setLiveAnnouncement(`Selected ${match.product.name} for estimate.`);
        return {
          ...prev,
          [objectId]: {
            object_id: objectId,
            product_id: match.product.id,
            variant_id: match.variant_id,
            retailer_offer_id: match.retailer_offer_id ?? null,
          },
        };
      });
    },
    [],
  );

  const handleClearSelection = useCallback((objectId: string) => {
    setSelections((prev) => {
      const next = { ...prev };
      delete next[objectId];
      return next;
    });
  }, []);

  const handleRefreshMatches = useCallback(async () => {
    if (!isBudgetFilterValid(budgetInput)) {
      setNotice({
        tone: "warning",
        title: "Invalid budget",
        message:
          "Enter a non-negative amount (up to 2 decimal places) or leave budget blank.",
      });
      return;
    }
    setIsRefreshingMatches(true);
    setNotice(null);
    try {
      const res = await fetch(
        `/api/designer/designs/${encodeURIComponent(designId)}/furniture-matches/refresh`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          cache: "no-store",
          body: JSON.stringify({
            currency,
            max_budget: normalizeBudgetFilterInput(budgetInput),
          }),
        },
      );
      if (res.status === 401) {
        onExpiredRef.current();
        return;
      }
      const payload = (await res.json().catch(() => null)) as unknown;
      if (!res.ok) {
        setNotice({
          tone: res.status === 503 ? "warning" : "error",
          title: "Refresh unavailable",
          message: extractErrorMessage(
            payload,
            "Unable to refresh catalogue matches right now.",
          ),
        });
        return;
      }
      setNotice({
        tone: "info",
        title: "Catalogue matches refreshed",
        message:
          "Updated from current eligible catalogue records without issuing any paid vision request.",
      });
      setReloadNonce((n) => n + 1);
    } catch {
      setNotice({
        tone: "error",
        title: "Network error",
        message: "Unable to contact the catalogue matching service.",
      });
    } finally {
      setIsRefreshingMatches(false);
    }
  }, [budgetInput, currency, designId]);

  const handleStartRecognition = useCallback(async () => {
    if (!consentChecked) {
      setNotice({
        tone: "warning",
        title: "Consent required",
        message: "Confirm consent before analyzing this generated design image.",
      });
      return;
    }
    setActionBusy(true);
    setNotice(null);
    try {
      const res = await fetch(
        `/api/designer/designs/${encodeURIComponent(designId)}/furniture-recognition`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          cache: "no-store",
          body: JSON.stringify({ consent_accepted: true }),
        },
      );
      if (res.status === 401) {
        onExpiredRef.current();
        return;
      }
      const payload = (await res.json().catch(() => null)) as unknown;
      if (!res.ok) {
        setNotice({
          tone: res.status === 503 ? "warning" : "error",
          title:
            res.status === 503
              ? "Recognition disabled"
              : "Could not start analysis",
          message: extractErrorMessage(
            payload,
            "Furniture recognition request could not be started.",
          ),
        });
        return;
      }
      setNotice({
        tone: "info",
        title: "Analysis requested",
        message: "Furniture recognition was queued. Refresh status shortly.",
      });
      setReloadNonce((n) => n + 1);
    } catch {
      setNotice({
        tone: "error",
        title: "Network error",
        message: "Unable to contact the furniture recognition service.",
      });
    } finally {
      setActionBusy(false);
    }
  }, [consentChecked, designId]);

  const selectedEstimateIds = useMemo(
    () => new Set(Object.keys(selections)),
    [selections],
  );

  const readyItems = useMemo(
    () => (state.kind === "ready" ? state.data.items : []),
    [state],
  );
  const selectedIndex = useMemo(() => {
    if (!selectedObjectId) return null;
    const idx = readyItems.findIndex(
      (i) => i.object.object_id === selectedObjectId,
    );
    return idx >= 0 ? idx + 1 : null;
  }, [readyItems, selectedObjectId]);

  const baseSelectedItem =
    selectedIndex !== null ? (readyItems[selectedIndex - 1] ?? null) : null;
  const activeSelectedItem =
    itemOverride && itemOverride.object.object_id === selectedObjectId
      ? itemOverride
      : baseSelectedItem;
  const currentSelection = selectedObjectId
    ? (selections[selectedObjectId] ?? null)
    : null;

  return (
    <section
      id="shop-your-design"
      aria-labelledby="shop-your-design-heading"
      className="space-y-6 rounded-2xl border border-border bg-surface p-5 shadow-[var(--shadow-subtle)] sm:p-6"
    >
      <div className="sr-only" role="status" aria-live="polite" aria-atomic="true">
        {liveAnnouncement}
      </div>

      <header className="flex flex-col justify-between gap-3 border-b border-border pb-4 sm:flex-row sm:items-end">
        <div className="space-y-1">
          <p className="type-label text-primary">Interactive Room Discovery</p>
          <h2 id="shop-your-design-heading" className="type-h2 text-foreground">
            Shop Your Design
          </h2>
          <p className="type-body-sm max-w-2xl text-muted-foreground">
            Explore numbered markers on your generated room concept, compare
            similar products and catalogue alternatives, and estimate a subtotal
            from verified same-currency offers.
          </p>
        </div>

        <Button
          variant="outline"
          size="sm"
          onClick={() => setReloadNonce((n) => n + 1)}
          disabled={state.kind === "loading" || actionBusy}
          className="shrink-0 rounded-[4px]"
        >
          Refresh Status
        </Button>
      </header>

      {notice ? (
        notice.tone === "error" ? (
          <FormError title={notice.title} message={notice.message} />
        ) : (
          <FormStatus
            tone={notice.tone}
            title={notice.title}
            message={notice.message}
          />
        )
      ) : null}

      {state.kind === "loading" ? (
        <div role="status" className="grid grid-cols-1 gap-6 lg:grid-cols-12">
          <div className="aspect-[4/3] animate-pulse rounded-xl bg-secondary lg:col-span-7" />
          <div className="h-72 animate-pulse rounded-xl bg-secondary lg:col-span-5" />
          <span className="sr-only">Loading Shop Your Design…</span>
        </div>
      ) : state.kind === "disabled" ? (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
          <div className="lg:col-span-7">
            <InteractiveDesignImage
              imageUrl={generatedImageUrl}
              alt={generatedImageAlt}
              naturalWidth={generatedWidth}
              naturalHeight={generatedHeight}
              loadError={generatedLoadError}
              isRefreshingImage={isRefreshingGenerated}
              items={[]}
              hotspotsVisible={false}
              selectedObjectId={null}
              selectedEstimateIds={selectedEstimateIds}
              onToggleHotspots={() => setHotspotsVisible((v) => !v)}
              onSelectObject={handleSelectObject}
              onImageError={onGeneratedImageError}
              onRefreshImage={onRefreshGeneratedImage}
            />
          </div>
          <div className="flex flex-col justify-center gap-3 lg:col-span-5">
            <FormStatus
              tone="warning"
              title="Interactive recommendations unavailable"
              message={state.message}
            />
            <p className="type-caption text-muted-foreground">
              Opening this page never starts paid AI furniture recognition
              automatically. Once approved vision providers, spending controls,
              and live catalogue wiring are enabled, recognized furniture
              markers and alternatives will appear here.
            </p>
          </div>
        </div>
      ) : state.kind === "error" ? (
        <FormError title="Could not load Shop Your Design" message={state.message} />
      ) : state.kind === "recognition_pending" ? (
        <div className="space-y-4">
          <Badge variant="neutral">
            {getRecognitionStatusLabel(state.run.status)}
          </Badge>
          {state.run.status === "not_started" ? (
            <div className="space-y-4 rounded-xl border border-border bg-secondary/35 p-4 sm:p-5">
              <p className="type-body-sm text-foreground">
                Furniture recognition has not been run for this design yet.
              </p>
              <label className="flex items-start gap-2.5 text-sm text-foreground">
                <input
                  type="checkbox"
                  checked={consentChecked}
                  onChange={(e) => setConsentChecked(e.target.checked)}
                  className="mt-1 h-4 w-4 rounded border-border accent-primary focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
                />
                <span>
                  I consent to analyzing this private generated design image to
                  identify furniture cues for catalogue matching.
                </span>
              </label>
              <Button
                variant="primary"
                size="sm"
                onClick={() => void handleStartRecognition()}
                disabled={actionBusy || !consentChecked}
                className="rounded-[4px]"
              >
                {actionBusy ? "Requesting…" : "Identify Furniture"}
              </Button>
            </div>
          ) : (
            <FormStatus
              tone="info"
              title={getRecognitionStatusLabel(state.run.status)}
              message="Check back shortly once furniture cues are ready."
            />
          )}
        </div>
      ) : (
        <div className="space-y-6">
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
            <div className="space-y-4 lg:col-span-7">
              <InteractiveDesignImage
                imageUrl={generatedImageUrl}
                alt={generatedImageAlt}
                naturalWidth={generatedWidth}
                naturalHeight={generatedHeight}
                loadError={generatedLoadError}
                isRefreshingImage={isRefreshingGenerated}
                items={state.data.items}
                hotspotsVisible={hotspotsVisible}
                selectedObjectId={selectedObjectId}
                selectedEstimateIds={selectedEstimateIds}
                onToggleHotspots={() => setHotspotsVisible((v) => !v)}
                onSelectObject={(id) => handleSelectObject(id, true)}
                onImageError={onGeneratedImageError}
                onRefreshImage={onRefreshGeneratedImage}
              />

              {state.data.analysis_limitations.length > 0 ? (
                <div className="rounded-lg border border-border bg-background/60 p-3.5">
                  <p className="type-caption font-semibold text-foreground">
                    Recognition limitations
                  </p>
                  <ul className="mt-1 list-disc space-y-1 pl-4 text-xs text-muted-foreground">
                    {state.data.analysis_limitations.map((lim, idx) => (
                      <li key={idx}>{lim}</li>
                    ))}
                  </ul>
                </div>
              ) : null}

              <div className="lg:hidden">
                <Button
                  variant="secondary"
                  size="sm"
                  fullWidth
                  onClick={() => setMobileDrawerOpen(true)}
                  disabled={!activeSelectedItem}
                  className="rounded-[4px]"
                >
                  {activeSelectedItem
                    ? `View Recommendations for ${activeSelectedItem.object.object_label}`
                    : "Select an item to view recommendations"}
                </Button>
              </div>
            </div>

            <div className="hidden lg:col-span-5 lg:block">
              <FurnitureRecommendationPanel
                item={activeSelectedItem}
                itemIndex={selectedIndex}
                activeView={activeView}
                isLoadingView={loadingView}
                currentSelection={currentSelection}
                onChangeView={(v) => void handleChangeView(v)}
                onToggleEstimateSelection={handleToggleEstimateSelection}
                onPreviewProduct={(prod, trigger) => {
                  previewTriggerRef.current = trigger;
                  setPreviewProduct(prod);
                }}
              />
            </div>
          </div>

          <FurnitureObjectList
            items={state.data.items}
            selectedObjectId={selectedObjectId}
            selectedEstimateIds={selectedEstimateIds}
            onSelectObject={(id) => handleSelectObject(id, true)}
            collapsibleOnMobile
          />

          <DesignFurnishingSummary
            recognizedCount={state.data.object_count}
            matchedCount={state.data.objects_with_matches}
            unmatchedCount={state.data.objects_without_matches}
            selectedCount={selectionList.length}
            currency={currency}
            budgetInput={budgetInput}
            summary={selectionList.length === 0 ? null : summary}
            isEstimating={selectionList.length > 0 && isEstimating}
            isRefreshing={isRefreshingMatches}
            estimateError={selectionList.length === 0 ? null : estimateError}
            onChangeCurrency={(c) => {
              setCurrency(c);
              setActiveView("best_match");
              setItemOverride(null);
            }}
            onChangeBudget={setBudgetInput}
            onRefreshMatches={() => void handleRefreshMatches()}
            onClearSelection={handleClearSelection}
          />

          <MobileRecommendationDrawer
            open={mobileDrawerOpen}
            onClose={() => setMobileDrawerOpen(false)}
            title={
              activeSelectedItem
                ? activeSelectedItem.object.object_label
                : "Recommendations"
            }
          >
            <FurnitureRecommendationPanel
              item={activeSelectedItem}
              itemIndex={selectedIndex}
              activeView={activeView}
              isLoadingView={loadingView}
              currentSelection={currentSelection}
              onChangeView={(v) => void handleChangeView(v)}
              onToggleEstimateSelection={handleToggleEstimateSelection}
              onPreviewProduct={(prod, trigger) => {
                previewTriggerRef.current = trigger;
                setPreviewProduct(prod);
              }}
            />
          </MobileRecommendationDrawer>
        </div>
      )}

      <ProductPreviewDialog
        product={previewProduct}
        onClose={handleClosePreview}
      />
    </section>
  );
}
