"use client";

import { useEffect, useState } from "react";
import { Badge, Button, Card, Input } from "@/components/ui";
import {
  getAvailabilityLabel,
  getFreshnessMeta,
  getOfferStatusMeta,
  previewVerifiedDiscount,
} from "@/lib/admin/attributes-offers-validation";
import type {
  AttributeValueRecord,
  EffectiveCategoryAttribute,
  RetailerOffer,
} from "@/types/attributes-offers";
import type { ProductVariant } from "@/types/products";

export interface ProductSpecsOffersPanelProps {
  readonly productId: string;
  readonly categoryId: string;
  readonly variants: ReadonlyArray<ProductVariant>;
  readonly canEditSpecs: boolean;
  readonly canManageOffers: boolean;
  readonly onUpdated?: () => void;
}

export function ProductSpecsOffersPanel({
  productId,
  categoryId,
  variants,
  canEditSpecs,
  canManageOffers,
  onUpdated,
}: ProductSpecsOffersPanelProps) {
  const [catAttrs, setCatAttrs] = useState<ReadonlyArray<EffectiveCategoryAttribute>>([]);
  const [draftValues, setDraftValues] = useState<Record<string, string>>({});
  const [offers, setOffers] = useState<ReadonlyArray<RetailerOffer>>([]);
  const [selectedVariantId, setSelectedVariantId] = useState(variants[0]?.id ?? "");
  const [specFeedback, setSpecFeedback] = useState<string | null>(null);
  const [isSavingSpecs, setIsSavingSpecs] = useState(false);

  // Discount preview scratch fields (read-only estimator; server Decimal is authoritative).
  const [previewCurrent, setPreviewCurrent] = useState("");
  const [previewRef, setPreviewRef] = useState("");
  const discountPreview = previewVerifiedDiscount({
    currentPrice: previewCurrent,
    referencePrice: previewRef,
    referencePriceType: "mrp_verified",
  });

  useEffect(() => {
    const controller = new AbortController();
    void (async () => {
      try {
        const [caRes, pvRes] = await Promise.all([
          fetch(`/api/admin/categories/${categoryId}/attributes`, { credentials: "same-origin", cache: "no-store", signal: controller.signal }),
          fetch(`/api/admin/products/${productId}/attributes`, { credentials: "same-origin", cache: "no-store", signal: controller.signal }),
        ]);
        if (controller.signal.aborted) return;
        if (caRes.ok) {
          setCatAttrs((await caRes.json()) as ReadonlyArray<EffectiveCategoryAttribute>);
        }
        if (pvRes.ok) {
          const vals = (await pvRes.json()) as ReadonlyArray<AttributeValueRecord>;
          const mapped: Record<string, string> = {};
          for (const v of vals) {
            if (v.value_text !== null) mapped[v.attribute_id] = v.value_text;
            else if (v.value_integer !== null) mapped[v.attribute_id] = String(v.value_integer);
            else if (v.value_decimal !== null) mapped[v.attribute_id] = v.value_decimal;
            else if (v.value_boolean !== null) mapped[v.attribute_id] = v.value_boolean ? "true" : "false";
            else if (v.value_enum !== null) mapped[v.attribute_id] = v.value_enum;
            else if (v.value_multi_enum !== null) mapped[v.attribute_id] = v.value_multi_enum.join(",");
          }
          setDraftValues(mapped);
        }
      } catch {
        // Non-fatal; leaves existing view empty without inventing data.
      }
    })();
    return () => controller.abort();
  }, [categoryId, productId]);

  useEffect(() => {
    if (!selectedVariantId) return;
    const controller = new AbortController();
    void (async () => {
      try {
        const res = await fetch(`/api/admin/products/${productId}/variants/${selectedVariantId}/offers`, {
          credentials: "same-origin",
          cache: "no-store",
          signal: controller.signal,
        });
        if (!controller.signal.aborted && res.ok) {
          setOffers((await res.json()) as ReadonlyArray<RetailerOffer>);
        }
      } catch {
        // Keep empty on network error.
      }
    })();
    return () => controller.abort();
  }, [productId, selectedVariantId]);

  async function handleSaveSpecs() {
    setIsSavingSpecs(true);
    setSpecFeedback(null);
    const values = catAttrs
      .filter((ca) => ca.definition.scope !== "variant" && ca.definition.is_active)
      .map((ca) => {
        const raw = (draftValues[ca.attribute_id] ?? "").trim();
        if (!raw) return null;
        const dt = ca.definition.data_type;
        if (dt === "integer") return { attribute_id: ca.attribute_id, value_integer: Number.parseInt(raw, 10) };
        if (dt === "decimal") return { attribute_id: ca.attribute_id, value_decimal: raw };
        if (dt === "boolean") return { attribute_id: ca.attribute_id, value_boolean: raw === "true" };
        if (dt === "enum") return { attribute_id: ca.attribute_id, value_enum: raw };
        if (dt === "multi_enum") return { attribute_id: ca.attribute_id, value_multi_enum: raw.split(",").map((s) => s.trim()).filter(Boolean) };
        return { attribute_id: ca.attribute_id, value_text: raw };
      })
      .filter((x): x is NonNullable<typeof x> => x !== null);

    try {
      const res = await fetch(`/api/admin/products/${productId}/attributes`, {
        method: "PUT",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ values }),
      });
      if (!res.ok) {
        const body = (await res.json().catch(() => ({}))) as { error?: { message?: string } };
        setSpecFeedback(body.error?.message ?? "Could not save specifications.");
        return;
      }
      setSpecFeedback("Specifications saved.");
      onUpdated?.();
    } finally {
      setIsSavingSpecs(false);
    }
  }

  return (
    <div className="space-y-6">
      <Card padding="lg" elevation="sm" className="space-y-4 bg-surface">
        <div className="space-y-1">
          <h2 className="type-h4 text-foreground">Specifications</h2>
          <p className="type-body-sm text-muted-foreground">
            Category-specific attributes (child overrides parent). Leave unknown specifications blank — never enter 0 or false as unknown.
          </p>
        </div>
        {specFeedback ? <p role="status" className="text-xs text-foreground">{specFeedback}</p> : null}
        {catAttrs.filter((a) => a.definition.scope !== "variant").length === 0 ? (
          <p className="text-xs text-muted-foreground">No attributes are bound to this category yet. Configure definitions under /admin/attributes.</p>
        ) : (
          <div className="grid gap-3 sm:grid-cols-2">
            {catAttrs
              .filter((a) => a.definition.scope !== "variant")
              .map((ca) => {
                const label = `${ca.definition.name}${ca.definition.unit ? ` (${ca.definition.unit})` : ""}${ca.is_required ? " *" : ""}${ca.is_inherited ? " [inherited]" : ""}`;
                const val = draftValues[ca.attribute_id] ?? "";
                if (ca.definition.data_type === "boolean") {
                  return (
                    <div key={ca.attribute_id} className="space-y-1">
                      <label htmlFor={`spec-${ca.attribute_id}`} className="block text-sm font-medium text-foreground">{label}</label>
                      <select id={`spec-${ca.attribute_id}`} value={val} disabled={!canEditSpecs} onChange={(e) => setDraftValues((p) => ({ ...p, [ca.attribute_id]: e.target.value }))} className="w-full rounded-lg border border-border-strong bg-surface px-3 py-2 text-sm text-foreground">
                        <option value="">Unknown</option>
                        <option value="true">Yes</option>
                        <option value="false">No</option>
                      </select>
                    </div>
                  );
                }
                if (ca.definition.data_type === "enum" && ca.definition.allowed_options) {
                  return (
                    <div key={ca.attribute_id} className="space-y-1">
                      <label htmlFor={`spec-${ca.attribute_id}`} className="block text-sm font-medium text-foreground">{label}</label>
                      <select id={`spec-${ca.attribute_id}`} value={val} disabled={!canEditSpecs} onChange={(e) => setDraftValues((p) => ({ ...p, [ca.attribute_id]: e.target.value }))} className="w-full rounded-lg border border-border-strong bg-surface px-3 py-2 text-sm text-foreground">
                        <option value="">Unknown</option>
                        {ca.definition.allowed_options.map((opt) => <option key={opt} value={opt}>{opt}</option>)}
                      </select>
                    </div>
                  );
                }
                return (
                  <Input
                    key={ca.attribute_id}
                    id={`spec-${ca.attribute_id}`}
                    label={label}
                    value={val}
                    disabled={!canEditSpecs}
                    onChange={(e) => setDraftValues((p) => ({ ...p, [ca.attribute_id]: e.target.value }))}
                  />
                );
              })}
          </div>
        )}
        {canEditSpecs && catAttrs.length > 0 ? (
          <div className="flex justify-end">
            <Button variant="secondary" size="sm" disabled={isSavingSpecs} onClick={() => void handleSaveSpecs()}>
              {isSavingSpecs ? "Saving…" : "Save Specifications"}
            </Button>
          </div>
        ) : null}
      </Card>

      <Card padding="lg" elevation="sm" className="space-y-4 bg-surface">
        <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h2 className="type-h4 text-foreground">Pricing and Availability</h2>
            <p className="type-body-sm text-muted-foreground">
              Observed external retailer offers. Retailer directory CRUD belongs to PART 13.8.
            </p>
          </div>
          {variants.length > 0 ? (
            <select aria-label="Select variant for offers" value={selectedVariantId} onChange={(e) => setSelectedVariantId(e.target.value)} className="rounded-lg border border-border-strong bg-surface px-3 py-2 text-xs text-foreground">
              {variants.map((v) => <option key={v.id} value={v.id}>{v.variant_name} ({v.sku})</option>)}
            </select>
          ) : null}
        </div>

        {offers.length === 0 ? (
          <p className="text-xs text-muted-foreground">No retailer offers recorded for this variant yet.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[600px] text-left text-xs">
              <thead>
                <tr className="border-b border-border text-muted-foreground">
                  <th className="py-2 pr-3 font-medium">Retailer</th>
                  <th className="py-2 pr-3 font-medium">Price</th>
                  <th className="py-2 pr-3 font-medium">Availability</th>
                  <th className="py-2 pr-3 font-medium">Freshness</th>
                  <th className="py-2 font-medium">Status</th>
                </tr>
              </thead>
              <tbody>
                {offers.map((o) => (
                  <tr key={o.id} className="border-b border-border/50 last:border-0">
                    <td className="py-2 pr-3 text-foreground">{o.retailer_name ?? o.retailer_id}</td>
                    <td className="py-2 pr-3 tabular-nums text-foreground">{o.current_price ? `${o.currency} ${o.current_price}` : "Unknown"}</td>
                    <td className="py-2 pr-3 text-muted-foreground">{getAvailabilityLabel(o.availability_status)}</td>
                    <td className="py-2 pr-3"><Badge variant={getFreshnessMeta(o.price_freshness).variant}>{getFreshnessMeta(o.price_freshness).label}</Badge></td>
                    <td className="py-2"><Badge variant={getOfferStatusMeta(o.offer_status).variant}>{getOfferStatusMeta(o.offer_status).label}</Badge></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {canManageOffers ? (
          <div className="grid gap-3 rounded-xl border border-border bg-secondary/20 p-3 sm:grid-cols-3">
            <Input id="disc-cur" label="Discount Preview: Current" value={previewCurrent} onChange={(e) => setPreviewCurrent(e.target.value)} />
            <Input id="disc-ref" label="Discount Preview: Verified Ref" value={previewRef} onChange={(e) => setPreviewRef(e.target.value)} />
            <div className="flex items-end pb-2 text-xs text-muted-foreground tabular-nums">
              {discountPreview ? `Verified savings: ${discountPreview.amount} (${discountPreview.percentage}%)` : "No verified discount (estimator only)."}
            </div>
          </div>
        ) : null}
      </Card>
    </div>
  );
}
