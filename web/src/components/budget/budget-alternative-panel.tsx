"use client";

import { useState } from "react";
import { Badge, Button } from "@/components/ui";
import { AffordableFurnitureCard } from "@/components/budget/affordable-furniture-card";
import { FurnitureAlternativeComparison } from "@/components/budget/furniture-alternative-comparison";
import { BudgetSubstitutionConfirmation } from "@/components/budget/budget-substitution-confirmation";
import {
  RECOMMENDATION_MODE_OPTIONS,
  type BudgetAlternativeCandidate,
  type BudgetAlternativesResponse,
  type RecommendationMode,
} from "@/types/budget-alternatives";

export interface BudgetAlternativePanelProps {
  readonly data: BudgetAlternativesResponse | null;
  readonly loading: boolean;
  readonly archived: boolean;
  readonly busy: boolean;
  readonly onChangeMode: (mode: RecommendationMode) => void;
  readonly onFilterChange: (filters: {
    readonly maxItemPrice: string;
    readonly desiredSavings: string;
    readonly onlyLowerPrice: boolean;
  }) => void;
  readonly onPreviewImpact: (candidate: BudgetAlternativeCandidate) => void;
  readonly onConfirmReplace: (candidate: BudgetAlternativeCandidate) => void;
  readonly onClose: () => void;
}

/**
 * Panel displaying ranked eligible furniture alternatives for a single selected budget item.
 * Keeps strict filters intact without silent relaxation and discloses policy limitations.
 */
export function BudgetAlternativePanel({
  data,
  loading,
  archived,
  busy,
  onChangeMode,
  onFilterChange,
  onPreviewImpact,
  onConfirmReplace,
  onClose,
}: BudgetAlternativePanelProps) {
  const [maxItemPrice, setMaxItemPrice] = useState("");
  const [desiredSavings, setDesiredSavings] = useState("");
  const [onlyLowerPrice, setOnlyLowerPrice] = useState(false);
  const [compareCandidate, setCompareCandidate] = useState<BudgetAlternativeCandidate | null>(null);
  const [confirmCandidate, setConfirmCandidate] = useState<BudgetAlternativeCandidate | null>(null);

  if (!data && !loading) return null;

  return (
    <section
      aria-label="Budget-based furniture alternatives"
      className="space-y-3 rounded-2xl border border-border bg-surface p-4"
    >
      <div className="flex flex-wrap items-start justify-between gap-2 border-b border-border pb-3">
        <div>
          <p className="type-caption text-primary">Deterministic Catalogue Alternatives</p>
          <h2 className="type-h3 text-foreground">
            {data ? `Alternatives for ${data.current_item.item_name}` : "Loading alternatives..."}
          </h2>
          {data ? (
            <p className="mt-0.5 text-[11px] text-muted-foreground">
              Evaluated {data.total_candidates_evaluated} candidate(s) · {data.eligible_alternative_count} eligible ·
              policy {data.ranking_policy_version} · zero paid AI requests.
            </p>
          ) : null}
        </div>
        <Button variant="outline" size="sm" onClick={onClose} className="rounded-[4px]">
          Close Panel
        </Button>
      </div>

      {data ? (
        <>
          <div className="flex flex-wrap items-end gap-2 text-xs">
            <label className="space-y-1">
              <span className="block font-medium text-muted-foreground">Ranking mode</span>
              <select
                value={data.mode}
                disabled={loading || busy}
                onChange={(e) => onChangeMode(e.target.value as RecommendationMode)}
                className="rounded-[4px] border border-border bg-background px-2.5 py-1.5 text-xs text-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
              >
                {RECOMMENDATION_MODE_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </label>

            <label className="space-y-1">
              <span className="block font-medium text-muted-foreground">
                Max unit price ({data.currency})
              </span>
              <input
                type="text"
                inputMode="decimal"
                placeholder="e.g. 25000.00"
                value={maxItemPrice}
                onChange={(e) => setMaxItemPrice(e.target.value)}
                className="w-32 rounded-[4px] border border-border bg-background px-2 py-1.5 text-xs text-foreground"
              />
            </label>

            <label className="space-y-1">
              <span className="block font-medium text-muted-foreground">
                Min savings ({data.currency})
              </span>
              <input
                type="text"
                inputMode="decimal"
                placeholder="e.g. 5000.00"
                value={desiredSavings}
                onChange={(e) => setDesiredSavings(e.target.value)}
                className="w-32 rounded-[4px] border border-border bg-background px-2 py-1.5 text-xs text-foreground"
              />
            </label>

            <label className="flex items-center gap-1.5 pb-1.5 text-muted-foreground">
              <input
                type="checkbox"
                checked={onlyLowerPrice}
                onChange={(e) => setOnlyLowerPrice(e.target.checked)}
                className="h-4 w-4 rounded border-border"
              />
              <span>Lower price only</span>
            </label>

            <Button
              variant="outline"
              size="sm"
              disabled={loading || busy}
              onClick={() =>
                onFilterChange({ maxItemPrice, desiredSavings, onlyLowerPrice })
              }
              className="rounded-[4px]"
            >
              Apply Filters
            </Button>
          </div>

          <p className="text-[11px] text-muted-foreground">{data.score_note}</p>

          {!data.is_projection_complete ? (
            <Badge variant="warning">
              Room budget contains unpriced items — affordability projections are incomplete
            </Badge>
          ) : null}

          {loading ? (
            <p className="p-4 text-center text-xs text-muted-foreground">
              Searching eligible catalogue alternatives...
            </p>
          ) : data.items.length === 0 ? (
            <div className="rounded-xl border border-dashed border-border bg-background/50 p-5 text-center text-xs text-muted-foreground">
              {data.no_match_reason || "No eligible alternatives matched your strict filter criteria."}
            </div>
          ) : (
            <div className="grid gap-3 md:grid-cols-2">
              {data.items.map((candidate) => (
                <AffordableFurnitureCard
                  key={`${candidate.product_id}-${candidate.variant_id}-${candidate.retailer_offer_id}`}
                  candidate={candidate}
                  productHref={`/furniture/product/${encodeURIComponent(candidate.product_slug)}`}
                  archived={archived}
                  busy={busy}
                  onCompare={(c) => setCompareCandidate(c)}
                  onPreviewImpact={onPreviewImpact}
                  onSelectReplace={(c) => setConfirmCandidate(c)}
                />
              ))}
            </div>
          )}

          <FurnitureAlternativeComparison
            open={compareCandidate !== null}
            currentItem={data.current_item}
            candidate={compareCandidate}
            onClose={() => setCompareCandidate(null)}
          />
          <BudgetSubstitutionConfirmation
            open={confirmCandidate !== null}
            currentItemName={data.current_item.item_name}
            candidate={confirmCandidate}
            applying={busy}
            onConfirm={(c) => {
              setConfirmCandidate(null);
              onConfirmReplace(c);
            }}
            onClose={() => setConfirmCandidate(null)}
          />
        </>
      ) : null}
    </section>
  );
}
