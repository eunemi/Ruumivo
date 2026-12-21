"use client";

import Link from "next/link";
import { Badge } from "@/components/ui";
import { WishlistItemActions } from "@/components/wishlist/wishlist-item-actions";
import { WishlistPriceChangeIndicator } from "@/components/wishlist/wishlist-price-change-indicator";
import { formatBudgetMoney } from "@/types/budget";
import type {
  WishlistItemPriority,
  WishlistItemResponse,
  WishlistResponse,
} from "@/types/wishlist";

export interface WishlistProductCardProps {
  readonly item: WishlistItemResponse;
  readonly collections: ReadonlyArray<WishlistResponse>;
  readonly busy: boolean;
  readonly onUpdatePriority: (itemId: string, priority: WishlistItemPriority) => void;
  readonly onUpdateNotes: (itemId: string, notes: string | null) => void;
  readonly onMove: (itemId: string, destinationId: string) => void;
  readonly onCopy: (itemId: string, destinationId: string) => void;
  readonly onAddToBudget: (item: WishlistItemResponse) => void;
  readonly onRemove: (itemId: string) => void;
}

/**
 * Displays a saved wishlist entry with server-verified catalogue details.
 * If unavailable/revoked, renders a safe unavailable-item state with zero restricted data or media.
 */
export function WishlistProductCard({
  item,
  collections,
  busy,
  onUpdatePriority,
  onUpdateNotes,
  onMove,
  onCopy,
  onAddToBudget,
  onRemove,
}: WishlistProductCardProps) {
  const pc = item.price_comparison;
  const imgUrl = item.is_available_in_catalogue
    ? item.image?.card_url || item.image?.thumbnail_url || item.image?.full_url || null
    : null;

  return (
    <article className="flex flex-col gap-3 rounded-2xl border border-border bg-surface p-4 text-xs">
      <div className="flex gap-3">
        <div className="h-24 w-24 shrink-0 overflow-hidden rounded-xl border border-border bg-secondary/40">
          {imgUrl ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img
              src={imgUrl}
              alt={item.image?.alt_text || item.product_name}
              className="h-full w-full object-cover"
              loading="lazy"
            />
          ) : (
            <div className="flex h-full w-full items-center justify-center p-2 text-center text-[10px] text-muted-foreground">
              {item.is_available_in_catalogue ? "No approved image" : "Unavailable"}
            </div>
          )}
        </div>

        <div className="min-w-0 flex-1 space-y-1">
          <div className="flex flex-wrap items-center gap-1.5">
            {item.is_available_in_catalogue && item.product_slug ? (
              <Link
                href={`/furniture/product/${encodeURIComponent(item.product_slug)}${item.variant_id ? `?variant=${encodeURIComponent(item.variant_id)}` : ""}`}
                className="truncate text-sm font-semibold text-foreground hover:text-primary hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
              >
                {item.product_name}
              </Link>
            ) : (
              <h3 className="text-sm font-semibold text-foreground">{item.product_name}</h3>
            )}
            <Badge variant={item.priority === "high" ? "accent" : "neutral"}>
              {item.priority}
            </Badge>
          </div>

          {!item.is_available_in_catalogue ? (
            <p className="text-[11px] text-warning">
              {item.unavailable_reason || "This product is currently unavailable in the catalogue."}
            </p>
          ) : (
            <>
              <p className="text-muted-foreground">
                {[item.brand_name, item.category_name, item.variant_name]
                  .filter(Boolean)
                  .join(" · ") || "Catalogue item"}
              </p>
              <div className="flex flex-wrap items-baseline gap-2 tabular-nums">
                <span className="text-sm font-semibold text-foreground">
                  {pc.current_price !== null && pc.current_currency
                    ? formatBudgetMoney(pc.current_price, pc.current_currency)
                    : "Price unavailable"}
                </span>
                {pc.saved_price !== null && pc.saved_currency ? (
                  <span className="text-[11px] text-muted-foreground">
                    Saved: {formatBudgetMoney(pc.saved_price, pc.saved_currency)}
                  </span>
                ) : null}
              </div>
              <div className="flex flex-wrap gap-1">
                <Badge
                  variant={
                    item.availability_status === "in_stock" && item.availability_freshness === "fresh"
                      ? "success"
                      : "warning"
                  }
                >
                  {item.availability_status.replace(/_/g, " ")} ({item.availability_freshness})
                </Badge>
                {item.retailer_name ? (
                  <Badge variant="neutral">{item.retailer_name}</Badge>
                ) : null}
              </div>
            </>
          )}
        </div>
      </div>

      <div className="space-y-1">
        <WishlistPriceChangeIndicator comparison={pc} />
        <p className="text-[11px] text-muted-foreground">{pc.explanation}</p>
      </div>

      <WishlistItemActions
        item={item}
        collections={collections}
        busy={busy}
        onUpdatePriority={onUpdatePriority}
        onUpdateNotes={onUpdateNotes}
        onMove={onMove}
        onCopy={onCopy}
        onAddToBudget={onAddToBudget}
        onRemove={onRemove}
      />
    </article>
  );
}
