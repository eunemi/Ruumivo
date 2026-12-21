"use client";

import { useCallback, useEffect, useState } from "react";
import {
  buildWishlistMembershipKey,
  type WishlistMembershipBatchResponse,
  type WishlistMembershipEntry,
} from "@/types/wishlist";

export interface WishlistMembershipItemRef {
  readonly productId: string;
  readonly variantId?: string | null;
}

export interface WishlistMembershipState {
  readonly defaultWishlistId: string | null;
  readonly byKey: Readonly<Record<string, WishlistMembershipEntry>>;
  readonly authRequired: boolean;
  readonly refresh: () => void;
  readonly setOptimisticSaved: (
    productId: string,
    variantId: string | null,
    nextSaved: boolean,
    favoriteItemId?: string | null,
  ) => void;
}

/**
 * Bounded batch membership fetcher (`POST /api/wishlists/membership`) eliminating N+1 queries.
 * Never persists private wishlist state in browser storage or fakes saved states.
 */
export function useWishlistMembership(
  refs: ReadonlyArray<WishlistMembershipItemRef>,
): WishlistMembershipState {
  const [defaultWishlistId, setDefaultWishlistId] = useState<string | null>(null);
  const [byKey, setByKey] = useState<Record<string, WishlistMembershipEntry>>({});
  const [authRequired, setAuthRequired] = useState(false);
  const [tick, setTick] = useState(0);

  const signature = refs
    .slice(0, 100)
    .map((r) => buildWishlistMembershipKey(r.productId, r.variantId ?? null))
    .join(",");

  useEffect(() => {
    if (!signature) return;
    let cancelled = false;
    const items = signature.split(",").map((pair) => {
      const [pid, vid] = pair.split(":");
      return { product_id: pid, variant_id: vid === "none" ? null : vid };
    });

    async function load() {
      try {
        const res = await fetch("/api/wishlists/membership", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          cache: "no-store",
          body: JSON.stringify({ items }),
        });
        if (cancelled) return;
        if (res.status === 401 || res.status === 403) {
          setAuthRequired(true);
          setDefaultWishlistId(null);
          setByKey({});
          return;
        }
        if (!res.ok) return;
        const body = (await res.json()) as WishlistMembershipBatchResponse;
        const nextMap: Record<string, WishlistMembershipEntry> = {};
        for (const e of body.entries) {
          nextMap[buildWishlistMembershipKey(e.product_id, e.variant_id)] = e;
        }
        setAuthRequired(false);
        setDefaultWishlistId(body.default_wishlist_id);
        setByKey(nextMap);
      } catch {
        // Leave state unmodified (never fabricate saved membership).
      }
    }
    void load();
    return () => {
      cancelled = true;
    };
  }, [signature, tick]);

  const refresh = useCallback(() => setTick((n) => n + 1), []);

  const setOptimisticSaved = useCallback(
    (
      productId: string,
      variantId: string | null,
      nextSaved: boolean,
      favoriteItemId: string | null = null,
    ) => {
      const key = buildWishlistMembershipKey(productId, variantId);
      setByKey((prev) => ({
        ...prev,
        [key]: {
          product_id: productId,
          variant_id: variantId,
          is_saved: nextSaved,
          is_in_favorites: nextSaved,
          wishlist_ids:
            nextSaved && defaultWishlistId ? [defaultWishlistId] : [],
          favorite_item_id: nextSaved ? favoriteItemId : null,
        },
      }));
    },
    [defaultWishlistId],
  );

  return { defaultWishlistId, byKey, authRequired, refresh, setOptimisticSaved };
}
