"use client";

import { useState } from "react";
import { CatalogueSignedImage } from "@/components/catalogue/catalogue-image";
import { WishlistButton } from "@/components/wishlist/wishlist-button";
import { Badge, Button, Input } from "@/components/ui";
import { formatPriceRange } from "@/lib/catalogue/constants";
import type { PublicProductCard } from "@/types/public-catalogue";
import type { PublicSearchResponse } from "@/types/public-search";

export interface SelectedReplacementCandidate {
  readonly product: PublicProductCard;
  readonly variantId: string;
  readonly referenceImageId: string | null;
}

export interface ReplacementProductPickerProps {
  readonly recommendedProducts: ReadonlyArray<PublicProductCard>;
  readonly selectedCandidate: SelectedReplacementCandidate | null;
  readonly onSelectCandidate: (candidate: SelectedReplacementCandidate | null) => void;
}

/**
 * Catalogue replacement candidate picker reusing existing read-only public catalogue search.
 * Clearly distinguishes the proposed replacement reference from the original recognized object.
 * Selecting a candidate NEVER edits the room image or initiates paid AI generation.
 */
export function ReplacementProductPicker({
  recommendedProducts,
  selectedCandidate,
  onSelectCandidate,
}: ReplacementProductPickerProps) {
  const [query, setQuery] = useState("");
  const [colorFilter, setColorFilter] = useState("");
  const [maxPrice, setMaxPrice] = useState("");
  const [searchResults, setSearchResults] = useState<ReadonlyArray<PublicProductCard>>([]);
  const [searching, setSearching] = useState(false);
  const [searchNotice, setSearchNotice] = useState<string | null>(null);

  const handleSearch = async (event: React.FormEvent) => {
    event.preventDefault();
    setSearching(true);
    setSearchNotice(null);
    try {
      const qs = new URLSearchParams({ currency: "INR", limit: "8" });
      if (query.trim()) qs.set("q", query.trim());
      if (colorFilter.trim()) qs.set("color", colorFilter.trim());
      if (maxPrice.trim() && /^(?:0|[1-9]\d{0,9})(?:\.\d{1,2})?$/.test(maxPrice.trim())) {
        qs.set("max_price", maxPrice.trim());
      }
      const res = await fetch(`/api/catalogue/search?${qs.toString()}`, {
        method: "GET",
        cache: "no-store",
      });
      if (!res.ok) {
        setSearchResults([]);
        setSearchNotice(
          res.status === 503
            ? "Catalogue search awaits backend configuration."
            : "Unable to search published catalogue right now.",
        );
        return;
      }
      const data = (await res.json()) as PublicSearchResponse;
      setSearchResults(data.items.map((item) => item.product));
      if (data.items.length === 0) {
        setSearchNotice("No eligible catalogue products matched your search.");
      }
    } catch {
      setSearchNotice("Unable to reach the catalogue search endpoint.");
    } finally {
      setSearching(false);
    }
  };

  const displayList =
    searchResults.length > 0 ? searchResults : recommendedProducts;

  return (
    <div className="space-y-4 rounded-xl border border-border bg-surface p-4">
      <div className="space-y-1">
        <h3 className="type-label text-foreground">
          Proposed Replacement Reference
        </h3>
        <p className="type-caption text-muted-foreground">
          Browse eligible published catalogue alternatives. Selecting a product
          does not insert it into the room image or guarantee exact reproduction.
        </p>
      </div>

      {selectedCandidate ? (
        <div className="flex items-center justify-between gap-3 rounded-lg border border-primary bg-primary/8 p-2.5">
          <div className="min-w-0">
            <p className="truncate font-sans text-xs font-semibold text-foreground">
              Reference: {selectedCandidate.product.name}
            </p>
            <p className="type-caption text-muted-foreground">
              Variant ID: {selectedCandidate.variantId.slice(0, 8)}… · Visual reference only
            </p>
          </div>
          <Button
            variant="outline"
            size="sm"
            onClick={() => onSelectCandidate(null)}
            className="shrink-0 rounded-[4px]"
          >
            Clear
          </Button>
        </div>
      ) : null}

      <form onSubmit={(e) => void handleSearch(e)} className="space-y-2.5">
        <Input
          id="picker-search-input"
          label="Search catalogue"
          placeholder="e.g., teak sofa, oak chair"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
        <div className="grid grid-cols-2 gap-2">
          <Input
            id="picker-color-input"
            label="Color"
            placeholder="Optional"
            value={colorFilter}
            onChange={(e) => setColorFilter(e.target.value)}
          />
          <Input
            id="picker-max-price-input"
            label="Max INR"
            inputMode="decimal"
            placeholder="Optional"
            value={maxPrice}
            onChange={(e) => setMaxPrice(e.target.value)}
          />
        </div>
        <Button
          type="submit"
          variant="secondary"
          size="sm"
          fullWidth
          disabled={searching}
          className="rounded-[4px]"
        >
          {searching ? "Searching…" : "Search Eligible Products"}
        </Button>
      </form>

      {searchNotice ? (
        <p className="type-caption text-muted-foreground">{searchNotice}</p>
      ) : null}

      {displayList.length === 0 ? (
        <p className="type-caption rounded-lg border border-dashed border-border p-3 text-center text-muted-foreground">
          No eligible replacement candidates loaded yet.
        </p>
      ) : (
        <ul className="space-y-2">
          {displayList.slice(0, 6).map((prod) => {
            const defaultVarId = prod.default_variant?.id ?? null;
            const isChosen = selectedCandidate?.product.id === prod.id;
            const priceLabel = prod.price_summary
              ? formatPriceRange(
                  prod.price_summary.minimum_eligible_price,
                  prod.price_summary.maximum_eligible_price,
                  prod.price_summary.currency,
                )
              : "Price unavailable";

            return (
              <li
                key={prod.id}
                className={`flex items-center gap-3 rounded-lg border p-2.5 ${
                  isChosen ? "border-primary bg-primary/8" : "border-border bg-background/60"
                }`}
              >
                <div className="h-14 w-16 shrink-0 overflow-hidden rounded-md bg-secondary">
                  <CatalogueSignedImage
                    src={prod.primary_image?.thumbnail_url ?? prod.primary_image?.card_url ?? null}
                    alt={prod.primary_image?.alt_text ?? prod.name}
                    placeholderLabel="No img"
                  />
                </div>
                <div className="min-w-0 flex-1 space-y-0.5">
                  <p className="truncate font-sans text-xs font-semibold text-foreground">
                    {prod.name}
                  </p>
                  <p className="type-caption truncate text-muted-foreground">
                    {prod.brand?.name ? `${prod.brand.name} · ` : ""}
                    {priceLabel}
                  </p>
                </div>
                <div className="flex shrink-0 items-center gap-1.5">
                  <WishlistButton
                    productId={prod.id}
                    productName={prod.name}
                    variantId={defaultVarId}
                  />
                  {defaultVarId ? (
                    <Button
                      variant={isChosen ? "primary" : "outline"}
                      size="sm"
                      onClick={() =>
                        onSelectCandidate(
                          isChosen
                            ? null
                            : {
                                product: prod,
                                variantId: defaultVarId,
                                referenceImageId: prod.primary_image?.id ?? null,
                              },
                        )
                      }
                      className="shrink-0 rounded-[4px]"
                    >
                      {isChosen ? "Selected" : "Choose"}
                    </Button>
                  ) : (
                    <Badge variant="warning">No variant</Badge>
                  )}
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
