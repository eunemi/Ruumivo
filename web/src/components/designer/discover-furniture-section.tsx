"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { FormError } from "@/components/auth/form-error";
import { FormStatus } from "@/components/auth/form-status";
import { FurnitureProductCard } from "@/components/catalogue/furniture-product-card";
import { ProductPreviewDialog } from "@/components/catalogue/product-preview-dialog";
import { Badge, Button, Input } from "@/components/ui";
import {
  getExplanationStatusTone,
  getMatchClassificationMeta,
  getRecognitionStatusLabel,
  isBudgetFilterValid,
  isWithinSelectedBudget,
  normalizeBudgetFilterInput,
} from "@/lib/designer/furniture-recognition";
import type {
  DetectedFurnitureObject,
  FurnitureObjectMatchesResponse,
  FurnitureRecognitionRunResponse,
} from "@/types/furniture-recognition";
import type {
  PublicProductCard,
  SupportedPublicCurrency,
} from "@/types/public-catalogue";

export interface DiscoverFurnitureSectionProps {
  readonly designId: string;
  readonly onSessionExpired?: () => void;
}

type LoadState =
  | { readonly kind: "loading" }
  | { readonly kind: "disabled"; readonly message: string }
  | { readonly kind: "error"; readonly message: string }
  | {
      readonly kind: "ready";
      readonly run: FurnitureRecognitionRunResponse;
    };

const CURRENCIES: ReadonlyArray<SupportedPublicCurrency> = [
  "INR",
  "USD",
  "EUR",
  "GBP",
];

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
 * Private design-scoped Furniture Recognition & Catalogue Alternatives section (PART 13.12).
 *
 * Uses attribute-based deterministic catalogue matching — never presents results as exact
 * product identification or image-embedding similarity percentages. Interactive image hotspots
 * are intentionally deferred to PART 13.13.
 */
export function DiscoverFurnitureSection({
  designId,
  onSessionExpired,
}: DiscoverFurnitureSectionProps) {
  const [state, setState] = useState<LoadState>({ kind: "loading" });
  const [objects, setObjects] = useState<ReadonlyArray<DetectedFurnitureObject>>([]);
  const [selectedObjectId, setSelectedObjectId] = useState<string | null>(null);
  const [matchesByObject, setMatchesByObject] = useState<
    Record<string, FurnitureObjectMatchesResponse>
  >({});
  const [matchesLoading, setMatchesLoading] = useState(false);
  const [matchesError, setMatchesError] = useState<string | null>(null);

  const [consentChecked, setConsentChecked] = useState(false);
  const [actionBusy, setActionBusy] = useState(false);
  const [actionNotice, setActionNotice] = useState<{
    readonly tone: "info" | "warning" | "error";
    readonly title: string;
    readonly message: string;
  } | null>(null);

  const [currency, setCurrency] = useState<SupportedPublicCurrency>("INR");
  const [budgetInput, setBudgetInput] = useState("");
  const [reloadTick, setReloadTick] = useState(0);

  const [previewProduct, setPreviewProduct] = useState<PublicProductCard | null>(null);
  const previewTriggerRef = useRef<HTMLButtonElement | null>(null);

  const handleClosePreview = useCallback(() => {
    setPreviewProduct(null);
    const trigger = previewTriggerRef.current;
    if (trigger) {
      queueMicrotask(() => trigger.focus());
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    let cancelled = false;

    async function loadRun() {
      setState({ kind: "loading" });
      setMatchesError(null);
      try {
        const res = await fetch(
          `/api/designer/designs/${encodeURIComponent(designId)}/furniture-recognition`,
          { method: "GET", cache: "no-store", signal: controller.signal },
        );
        if (cancelled) return;
        if (res.status === 401) {
          onSessionExpired?.();
          return;
        }
        const payload = (await res.json().catch(() => null)) as unknown;
        if (res.status === 503) {
          setState({
            kind: "disabled",
            message: extractErrorMessage(
              payload,
              "AI furniture recognition is currently disabled pending provider approval, spending authorization, and live database wiring.",
            ),
          });
          return;
        }
        if (!res.ok) {
          setState({
            kind: "error",
            message: extractErrorMessage(
              payload,
              "Unable to load furniture discovery status right now.",
            ),
          });
          return;
        }
        const run = payload as FurnitureRecognitionRunResponse;
        setState({ kind: "ready", run });

        if (run.status === "completed" || run.status === "partial") {
          const objRes = await fetch(
            `/api/designer/designs/${encodeURIComponent(designId)}/furniture-objects`,
            { method: "GET", cache: "no-store", signal: controller.signal },
          );
          if (cancelled) return;
          if (objRes.status === 401) {
            onSessionExpired?.();
            return;
          }
          if (objRes.ok) {
            const loadedObjs = (await objRes.json()) as DetectedFurnitureObject[];
            setObjects(loadedObjs);
            setSelectedObjectId((prev) =>
              prev && loadedObjs.some((o) => o.object_id === prev)
                ? prev
                : (loadedObjs[0]?.object_id ?? null),
            );
          }
        } else {
          setObjects([]);
          setSelectedObjectId(null);
        }
      } catch {
        if (!cancelled && !controller.signal.aborted) {
          setState({
            kind: "error",
            message: "Unable to reach the furniture discovery service.",
          });
        }
      }
    }

    void loadRun();
    return () => {
      cancelled = true;
      controller.abort();
    };
  }, [designId, reloadTick, onSessionExpired]);

  useEffect(() => {
    if (!selectedObjectId || matchesByObject[selectedObjectId]) {
      return;
    }
    const controller = new AbortController();
    let cancelled = false;

    async function loadMatches(objectId: string) {
      setMatchesLoading(true);
      setMatchesError(null);
      try {
        const res = await fetch(
          `/api/designer/designs/${encodeURIComponent(designId)}/furniture-objects/${encodeURIComponent(objectId)}/matches`,
          { method: "GET", cache: "no-store", signal: controller.signal },
        );
        if (cancelled) return;
        if (res.status === 401) {
          onSessionExpired?.();
          return;
        }
        const payload = (await res.json().catch(() => null)) as unknown;
        if (!res.ok) {
          setMatchesError(
            extractErrorMessage(
              payload,
              "Unable to retrieve catalogue alternatives for this item.",
            ),
          );
          return;
        }
        const data = payload as FurnitureObjectMatchesResponse;
        setMatchesByObject((prev) => ({ ...prev, [objectId]: data }));
      } catch {
        if (!cancelled && !controller.signal.aborted) {
          setMatchesError("Unable to load catalogue alternatives right now.");
        }
      } finally {
        if (!cancelled) {
          setMatchesLoading(false);
        }
      }
    }

    void loadMatches(selectedObjectId);
    return () => {
      cancelled = true;
      controller.abort();
    };
  }, [designId, selectedObjectId, matchesByObject, onSessionExpired]);

  async function handleStartRecognition() {
    if (!consentChecked) {
      setActionNotice({
        tone: "warning",
        title: "Consent required",
        message:
          "Please confirm consent before requesting analysis of your generated room design.",
      });
      return;
    }
    setActionBusy(true);
    setActionNotice(null);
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
        onSessionExpired?.();
        return;
      }
      const payload = (await res.json().catch(() => null)) as unknown;
      if (res.status === 503) {
        setActionNotice({
          tone: "warning",
          title: "Recognition disabled",
          message: extractErrorMessage(
            payload,
            "AI furniture recognition is disabled pending provider approval and spending controls.",
          ),
        });
        return;
      }
      if (!res.ok) {
        setActionNotice({
          tone: "error",
          title: "Could not start analysis",
          message: extractErrorMessage(
            payload,
            "Furniture recognition request was rejected.",
          ),
        });
        return;
      }
      setActionNotice({
        tone: "info",
        title: "Analysis requested",
        message:
          "Furniture recognition has been queued. Use Refresh Status to check progress.",
      });
      setReloadTick((prev) => prev + 1);
    } catch {
      setActionNotice({
        tone: "error",
        title: "Network error",
        message: "Unable to contact the furniture recognition endpoint.",
      });
    } finally {
      setActionBusy(false);
    }
  }

  async function handleRefreshMatches() {
    if (!isBudgetFilterValid(budgetInput)) {
      setActionNotice({
        tone: "warning",
        title: "Invalid budget",
        message:
          "Enter a valid non-negative number (up to 2 decimals) or leave the budget field blank.",
      });
      return;
    }
    setActionBusy(true);
    setActionNotice(null);
    try {
      const normalizedBudget = normalizeBudgetFilterInput(budgetInput);
      const res = await fetch(
        `/api/designer/designs/${encodeURIComponent(designId)}/furniture-matches/refresh`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          cache: "no-store",
          body: JSON.stringify({
            currency,
            max_budget: normalizedBudget,
          }),
        },
      );
      if (res.status === 401) {
        onSessionExpired?.();
        return;
      }
      const payload = (await res.json().catch(() => null)) as unknown;
      if (res.status === 503) {
        setActionNotice({
          tone: "warning",
          title: "Catalogue matching disabled",
          message: extractErrorMessage(
            payload,
            "Catalogue matching refresh is currently disabled by configuration.",
          ),
        });
        return;
      }
      if (!res.ok) {
        setActionNotice({
          tone: "error",
          title: "Refresh failed",
          message: extractErrorMessage(
            payload,
            "Unable to refresh catalogue alternatives right now.",
          ),
        });
        return;
      }
      const refreshed = payload as ReadonlyArray<FurnitureObjectMatchesResponse>;
      const nextMap: Record<string, FurnitureObjectMatchesResponse> = {};
      for (const entry of refreshed) {
        nextMap[entry.object.object_id] = entry;
      }
      setMatchesByObject(nextMap);
      setActionNotice({
        tone: "info",
        title: "Catalogue alternatives refreshed",
        message:
          "Re-ranked using current catalogue records and offers without running another paid vision request.",
      });
    } catch {
      setActionNotice({
        tone: "error",
        title: "Network error",
        message: "Unable to reach the catalogue matching service.",
      });
    } finally {
      setActionBusy(false);
    }
  }

  const selectedMatches = selectedObjectId
    ? (matchesByObject[selectedObjectId] ?? null)
    : null;
  const selectedObject = selectedObjectId
    ? (objects.find((o) => o.object_id === selectedObjectId) ?? null)
    : null;

  return (
    <section
      aria-labelledby="discover-furniture-heading"
      className="space-y-6 rounded-2xl border border-border bg-surface p-5 shadow-[var(--shadow-subtle)] sm:p-6"
    >
      <div className="flex flex-col justify-between gap-3 border-b border-border pb-4 sm:flex-row sm:items-end">
        <div className="space-y-1">
          <p className="type-label text-primary">
            Furniture identified in your design
          </p>
          <h2
            id="discover-furniture-heading"
            className="type-h2 text-foreground"
          >
            Discover Furniture from This Design
          </h2>
          <p className="type-body-sm max-w-2xl text-muted-foreground">
            Explore similar products and catalogue alternatives matched by
            recorded attributes, style, currency, and budget. Results are not
            exact product identifications or visual embedding similarity scores.
          </p>
        </div>

        <Button
          variant="outline"
          size="sm"
          onClick={() => setReloadTick((prev) => prev + 1)}
          disabled={state.kind === "loading" || actionBusy}
          className="shrink-0 rounded-[4px]"
        >
          Refresh Status
        </Button>
      </div>

      {actionNotice ? (
        actionNotice.tone === "error" ? (
          <FormError title={actionNotice.title} message={actionNotice.message} />
        ) : (
          <FormStatus
            tone={actionNotice.tone}
            title={actionNotice.title}
            message={actionNotice.message}
          />
        )
      ) : null}

      {state.kind === "loading" ? (
        <div role="status" className="space-y-3 py-4">
          <div className="h-5 w-48 animate-pulse rounded bg-secondary" />
          <div className="h-24 w-full animate-pulse rounded-xl bg-secondary" />
          <span className="sr-only">Loading furniture discovery status…</span>
        </div>
      ) : state.kind === "disabled" ? (
        <FormStatus
          tone="warning"
          title="AI furniture recognition unavailable"
          message={state.message}
        />
      ) : state.kind === "error" ? (
        <FormError title="Could not load discovery" message={state.message} />
      ) : (
        <div className="space-y-6">
          <div className="flex flex-wrap items-center gap-2">
            <Badge
              variant={
                state.run.status === "completed"
                  ? "success"
                  : state.run.status === "failed" ||
                      state.run.status === "unavailable"
                    ? "warning"
                    : "neutral"
              }
            >
              {getRecognitionStatusLabel(state.run.status)}
            </Badge>
            {state.run.reused_cached_run ? (
              <Badge variant="neutral">Reused existing analysis</Badge>
            ) : null}
            {state.run.object_count > 0 ? (
              <span className="type-caption text-muted-foreground">
                {state.run.object_count} item
                {state.run.object_count === 1 ? "" : "s"} identified
              </span>
            ) : null}
          </div>

          {state.run.status === "not_started" ? (
            <div className="space-y-4 rounded-xl border border-border bg-secondary/35 p-4 sm:p-5">
              <p className="type-body-sm text-foreground">
                Analyze this room design to surface visible furniture categories
                and retrieve eligible catalogue alternatives.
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
                  identify visible furniture cues for catalogue matching.
                </span>
              </label>
              <div className="flex flex-wrap items-center gap-3">
                <Button
                  variant="primary"
                  size="sm"
                  onClick={() => void handleStartRecognition()}
                  disabled={actionBusy || !consentChecked}
                  className="rounded-[4px]"
                >
                  {actionBusy ? "Requesting…" : "Identify Furniture"}
                </Button>
                <span className="type-caption text-muted-foreground">
                  Live vision analysis runs only when an approved provider and
                  spending controls are enabled.
                </span>
              </div>
            </div>
          ) : state.run.status === "queued" ||
            state.run.status === "processing" ? (
            <FormStatus
              tone="info"
              title="Analysis in progress"
              message="We are preparing furniture cues from this generated design. Refresh status in a moment to view identified items."
            />
          ) : state.run.status === "failed" ||
            state.run.status === "cancelled" ||
            state.run.status === "unavailable" ? (
            <FormStatus
              tone="warning"
              title={getRecognitionStatusLabel(state.run.status)}
              message="No catalogue matches are available for this design yet."
            />
          ) : null}

          {state.run.analysis_limitations.length > 0 ? (
            <div className="rounded-lg border border-border bg-background/60 p-3.5">
              <p className="type-caption font-semibold text-foreground">
                Analysis limitations
              </p>
              <ul className="mt-1.5 list-disc space-y-1 pl-4 text-xs text-muted-foreground">
                {state.run.analysis_limitations.map((lim, idx) => (
                  <li key={idx}>{lim}</li>
                ))}
              </ul>
            </div>
          ) : null}

          {objects.length > 0 ? (
            <div className="space-y-6">
              <div className="flex flex-col gap-3 rounded-xl border border-border bg-secondary/25 p-4 sm:flex-row sm:items-end sm:justify-between">
                <div className="flex flex-col gap-3 sm:flex-row sm:items-end">
                  <div className="space-y-1">
                    <label
                      htmlFor="rec-currency-select"
                      className="type-caption font-medium text-foreground"
                    >
                      Currency
                    </label>
                    <select
                      id="rec-currency-select"
                      value={currency}
                      onChange={(e) =>
                        setCurrency(e.target.value as SupportedPublicCurrency)
                      }
                      className="h-9 rounded-[4px] border border-border bg-surface px-2.5 text-sm text-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
                    >
                      {CURRENCIES.map((cur) => (
                        <option key={cur} value={cur}>
                          {cur}
                        </option>
                      ))}
                    </select>
                  </div>
                  <Input
                    id="rec-budget-input"
                    label={`Max budget (${currency})`}
                    type="text"
                    inputMode="decimal"
                    placeholder="Optional"
                    value={budgetInput}
                    onChange={(e) => setBudgetInput(e.target.value)}
                    containerClassName="w-full sm:w-44"
                  />
                </div>

                <Button
                  variant="secondary"
                  size="sm"
                  onClick={() => void handleRefreshMatches()}
                  disabled={actionBusy}
                  className="shrink-0 rounded-[4px]"
                >
                  {actionBusy ? "Refreshing…" : "Refresh Catalogue Matches"}
                </Button>
              </div>

              <div
                role="tablist"
                aria-label="Identified furniture items"
                className="flex flex-wrap gap-2"
              >
                {objects.map((obj) => {
                  const active = obj.object_id === selectedObjectId;
                  return (
                    <button
                      key={obj.object_id}
                      role="tab"
                      type="button"
                      aria-selected={active}
                      onClick={() => setSelectedObjectId(obj.object_id)}
                      className={`inline-flex items-center gap-2 rounded-full border px-3.5 py-1.5 text-sm font-medium transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring ${
                        active
                          ? "border-primary bg-primary text-primary-foreground"
                          : "border-border bg-background text-foreground hover:border-border-strong"
                      }`}
                    >
                      <span>{obj.object_label}</span>
                      {obj.visibility_status !== "visible" ? (
                        <span className="text-xs opacity-80">
                          ({obj.visibility_status})
                        </span>
                      ) : null}
                    </button>
                  );
                })}
              </div>

              {selectedObject ? (
                <div className="space-y-4">
                  <div className="flex flex-wrap gap-2 text-xs text-muted-foreground">
                    {selectedObject.dominant_colors.length > 0 ? (
                      <span>
                        Colors: {selectedObject.dominant_colors.join(", ")}
                      </span>
                    ) : null}
                    {selectedObject.material_candidates.length > 0 ? (
                      <span>
                        · Material cues:{" "}
                        {selectedObject.material_candidates.join(", ")}
                      </span>
                    ) : null}
                    {selectedObject.shape ? (
                      <span>· Shape cue: {selectedObject.shape}</span>
                    ) : null}
                  </div>

                  {selectedObject.uncertainty_notes.length > 0 ? (
                    <ul className="space-y-1 text-xs text-muted-foreground">
                      {selectedObject.uncertainty_notes.map((note, idx) => (
                        <li key={idx}>Note: {note}</li>
                      ))}
                    </ul>
                  ) : null}

                  {matchesLoading ? (
                    <div role="status" className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
                      <div className="h-72 animate-pulse rounded-xl bg-secondary" />
                      <div className="h-72 animate-pulse rounded-xl bg-secondary" />
                      <span className="sr-only">Loading similar products…</span>
                    </div>
                  ) : matchesError ? (
                    <FormError title="Match retrieval failed" message={matchesError} />
                  ) : selectedMatches && selectedMatches.matches.length > 0 ? (
                    <div className="space-y-4">
                      <p className="type-caption text-muted-foreground">
                        {selectedMatches.classification_note}
                      </p>
                      <div className="grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-3">
                        {selectedMatches.matches.map((match) => {
                          const clsMeta = getMatchClassificationMeta(
                            match.match_classification,
                          );
                          const withinBudget = isWithinSelectedBudget(
                            match.explanations,
                          );
                          return (
                            <div
                              key={`${match.product.id}-${match.variant_id}`}
                              className="flex flex-col gap-2"
                            >
                              <div className="flex flex-wrap gap-1.5">
                                <Badge variant={clsMeta.badgeVariant}>
                                  {clsMeta.label}
                                </Badge>
                                {withinBudget ? (
                                  <Badge variant="success">
                                    Within your selected budget
                                  </Badge>
                                ) : null}
                              </div>
                              <FurnitureProductCard
                                product={match.product}
                                onPreview={(prod, trigger) => {
                                  previewTriggerRef.current = trigger;
                                  setPreviewProduct(prod);
                                }}
                              />
                              <ul
                                aria-label={`Match notes for ${match.product.name}`}
                                className="flex flex-wrap gap-1.5"
                              >
                                {match.explanations.map((exp, idx) => (
                                  <li key={`${exp.factor}-${idx}`}>
                                    <Badge
                                      variant={getExplanationStatusTone(
                                        exp.status,
                                      )}
                                    >
                                      {exp.detail}
                                    </Badge>
                                  </li>
                                ))}
                              </ul>
                            </div>
                          );
                        })}
                      </div>
                    </div>
                  ) : (
                    <div className="rounded-xl border border-dashed border-border bg-background/60 p-6 text-center">
                      <p className="font-sans text-sm font-semibold text-foreground">
                        No eligible catalogue alternatives found yet
                      </p>
                      <p className="type-caption mt-1 text-muted-foreground">
                        Try adjusting your currency or budget cap, or check back
                        as more verified catalogue products are published.
                      </p>
                    </div>
                  )}
                </div>
              ) : null}
            </div>
          ) : state.run.status === "completed" ||
            state.run.status === "partial" ? (
            <div className="rounded-xl border border-dashed border-border bg-background/60 p-6 text-center">
              <p className="font-sans text-sm font-semibold text-foreground">
                No furniture items were confidently identified
              </p>
              <p className="type-caption mt-1 text-muted-foreground">
                This design did not return identifiable furniture cues matching
                our catalogue taxonomy.
              </p>
            </div>
          ) : null}
        </div>
      )}

      <ProductPreviewDialog
        product={previewProduct}
        onClose={handleClosePreview}
      />
    </section>
  );
}
