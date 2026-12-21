"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useRef, useState } from "react";
import type { WishlistItemResponse, WishlistMembershipBatchResponse } from "@/types/wishlist";

export interface WishlistButtonProps {
  readonly productId: string;
  readonly productName: string;
  readonly variantId?: string | null;
  readonly preferredRetailerOfferId?: string | null;
  readonly sourceDesignRevisionId?: string | null;
  readonly defaultWishlistId?: string | null;
  readonly initialSaved?: boolean;
  readonly initialFavoriteItemId?: string | null;
  readonly onSavedChange?: (saved: boolean, itemId: string | null) => void;
  readonly size?: "sm" | "md";
  readonly className?: string;
}

/**
 * Reusable heart-shaped Favorites toggle backed strictly by server-confirmed membership.
 * Features optimistic UI with rollback on error, duplicate-click locking, and a safe
 * internal sign-in prompt preserving the return path when unauthenticated.
 */
export function WishlistButton({
  productId,
  productName,
  variantId = null,
  preferredRetailerOfferId = null,
  sourceDesignRevisionId = null,
  defaultWishlistId: initialWishlistId = null,
  initialSaved = false,
  initialFavoriteItemId = null,
  onSavedChange,
  size = "sm",
  className = "",
}: WishlistButtonProps) {
  const pathname = usePathname() || "/furniture";
  const [saved, setSaved] = useState(initialSaved);
  const [favItemId, setFavItemId] = useState<string | null>(initialFavoriteItemId);
  const [wishlistId, setWishlistId] = useState<string | null>(initialWishlistId);
  const [busy, setBusy] = useState(false);
  const [needsAuth, setNeedsAuth] = useState(false);
  const [feedback, setFeedback] = useState<string | null>(null);
  const inFlightRef = useRef(false);

  const [prevInitialSaved, setPrevInitialSaved] = useState(initialSaved);
  const [prevInitialItemId, setPrevInitialItemId] = useState(initialFavoriteItemId);
  const [prevInitialWishlistId, setPrevInitialWishlistId] = useState(initialWishlistId);

  if (initialSaved !== prevInitialSaved) {
    setPrevInitialSaved(initialSaved);
    if (!busy) setSaved(initialSaved);
  }
  if (initialFavoriteItemId !== prevInitialItemId) {
    setPrevInitialItemId(initialFavoriteItemId);
    if (!busy) setFavItemId(initialFavoriteItemId);
  }
  if (initialWishlistId !== prevInitialWishlistId) {
    setPrevInitialWishlistId(initialWishlistId);
    if (initialWishlistId) setWishlistId(initialWishlistId);
  }

  const displaySaved = saved;

  const ensureWishlistId = async (): Promise<string | null> => {
    if (wishlistId) return wishlistId;
    const res = await fetch("/api/wishlists/membership", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      cache: "no-store",
      body: JSON.stringify({
        items: [{ product_id: productId, variant_id: variantId }],
      }),
    });
    if (res.status === 401 || res.status === 403) {
      setNeedsAuth(true);
      return null;
    }
    if (!res.ok) return null;
    const data = (await res.json()) as WishlistMembershipBatchResponse;
    setWishlistId(data.default_wishlist_id);
    const entry = data.entries[0];
    if (entry?.favorite_item_id) setFavItemId(entry.favorite_item_id);
    return data.default_wishlist_id;
  };

  const handleToggle = async () => {
    if (inFlightRef.current) return;
    inFlightRef.current = true;
    setBusy(true);
    setFeedback(null);
    setNeedsAuth(false);

    const prevSaved = displaySaved;
    const prevItemId = favItemId ?? initialFavoriteItemId;
    const nextSaved = !prevSaved;

    // Optimistic state with guaranteed rollback on error/unauth.
    setSaved(nextSaved);

    try {
      const targetWishlistId = await ensureWishlistId();
      if (!targetWishlistId) {
        setSaved(prevSaved);
        setFeedback(needsAuth ? null : "Could not connect to Favorites.");
        return;
      }

      if (nextSaved) {
        const res = await fetch(
          `/api/wishlists/${encodeURIComponent(targetWishlistId)}/items`,
          {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            cache: "no-store",
            body: JSON.stringify({
              product_id: productId,
              variant_id: variantId,
              preferred_retailer_offer_id: preferredRetailerOfferId,
              source_design_revision_id: sourceDesignRevisionId,
            }),
          },
        );
        if (res.status === 401 || res.status === 403) {
          setSaved(prevSaved);
          setNeedsAuth(true);
          return;
        }
        if (!res.ok) {
          setSaved(prevSaved);
          setFeedback(res.status === 503 ? "Wishlist unavailable." : "Save failed.");
          return;
        }
        const created = (await res.json()) as WishlistItemResponse;
        setFavItemId(created.id);
        setSaved(true);
        onSavedChange?.(true, created.id);
      } else {
        const itemIdToRemove = prevItemId;
        if (!itemIdToRemove) {
          setSaved(prevSaved);
          setFeedback("Refresh to remove item.");
          return;
        }
        const res = await fetch(
          `/api/wishlists/${encodeURIComponent(targetWishlistId)}/items/${encodeURIComponent(itemIdToRemove)}`,
          { method: "DELETE", cache: "no-store" },
        );
        if (res.status === 401 || res.status === 403) {
          setSaved(prevSaved);
          setNeedsAuth(true);
          return;
        }
        if (!res.ok && res.status !== 404) {
          setSaved(prevSaved);
          setFeedback("Remove failed.");
          return;
        }
        setFavItemId(null);
        setSaved(false);
        onSavedChange?.(false, null);
      }
    } catch {
      setSaved(prevSaved);
      setFeedback("Network error.");
    } finally {
      inFlightRef.current = false;
      setBusy(false);
    }
  };

  const safeNext = pathname.startsWith("/") && !pathname.startsWith("//") ? pathname : "/furniture";
  const btnSize = size === "md" ? "h-10 w-10" : "h-9 w-9";

  return (
    <div className={`inline-flex flex-col items-end gap-1 ${className}`}>
      <button
        type="button"
        aria-pressed={displaySaved}
        aria-label={
          displaySaved
            ? `Remove ${productName} from Favorites`
            : `Save ${productName} to Favorites`
        }
        disabled={busy}
        onClick={() => void handleToggle()}
        className={`inline-flex ${btnSize} items-center justify-center rounded-full border transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring disabled:opacity-60 ${
          displaySaved
            ? "border-primary bg-primary/10 text-primary"
            : "border-border bg-surface/95 text-foreground hover:border-border-strong hover:bg-secondary"
        }`}
      >
        <svg
          aria-hidden="true"
          viewBox="0 0 24 24"
          className="h-4 w-4"
          fill={displaySaved ? "currentColor" : "none"}
          stroke="currentColor"
          strokeWidth={2}
        >
          <path
            strokeLinecap="round"
            strokeLinejoin="round"
            d="M20.84 4.61a5.5 5.5 0 0 0-7.78 0L12 5.67l-1.06-1.06a5.5 5.5 0 0 0-7.78 7.78l1.06 1.06L12 21.23l7.78-7.78 1.06-1.06a5.5 5.5 0 0 0 0-7.78Z"
          />
        </svg>
      </button>
      {needsAuth ? (
        <Link
          href={`/login?next=${encodeURIComponent(safeNext)}`}
          className="rounded-[4px] bg-surface/95 px-2 py-0.5 text-[10px] font-medium text-primary underline shadow-[var(--shadow-subtle)]"
        >
          Sign in to save
        </Link>
      ) : null}
      {feedback ? (
        <span role="status" className="text-[10px] text-warning">
          {feedback}
        </span>
      ) : null}
    </div>
  );
}
