"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  DesignerApiClientError,
  getDesignComparison,
  getDesignImageUrl,
  getDesignSourceImageUrl,
} from "@/lib/designer/api-client";
import { MAX_SIGNED_URL_REFRESH_ATTEMPTS } from "@/lib/designer/comparison";
import { isSafePrivateImageUrl } from "@/lib/designer/validation";
import type { DesignComparisonResponse } from "@/types/comparison";

export interface UsePrivateComparisonImagesParams {
  readonly projectId: string;
  readonly roomId: string;
  readonly designId: string;
  readonly onSessionExpired: () => void;
}

export interface UsePrivateComparisonImagesResult {
  readonly comparison: DesignComparisonResponse | null;
  readonly sourceUrl: string | null;
  readonly generatedUrl: string | null;
  readonly isLoading: boolean;
  readonly isRefreshingSource: boolean;
  readonly isRefreshingGenerated: boolean;
  readonly error: {
    readonly code: string;
    readonly message: string;
    readonly recoverable: boolean;
  } | null;
  readonly sourceLoadError: string | null;
  readonly generatedLoadError: string | null;
  readonly reloadComparison: () => void;
  readonly handleSourceImageError: () => void;
  readonly handleGeneratedImageError: () => void;
  readonly refreshSourceUrlManual: () => void;
  readonly refreshGeneratedUrlManual: () => void;
}

/**
 * Loads authorized comparison metadata + private signed URLs with:
 * - AbortController + monotonic request tokens (prevents stale responses overwriting newer designs)
 * - In-flight deduplication and bounded retry (max 1 automatic refresh per image)
 * - Immediate clearing of obsolete signed URLs on design switch or 401 session loss
 * - Zero persistence of signed URLs in localStorage/sessionStorage
 */
export function usePrivateComparisonImages({
  projectId,
  roomId,
  designId,
  onSessionExpired,
}: UsePrivateComparisonImagesParams): UsePrivateComparisonImagesResult {
  const [comparison, setComparison] =
    useState<DesignComparisonResponse | null>(null);
  const [sourceUrl, setSourceUrl] = useState<string | null>(null);
  const [generatedUrl, setGeneratedUrl] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [isRefreshingSource, setIsRefreshingSource] = useState(false);
  const [isRefreshingGenerated, setIsRefreshingGenerated] = useState(false);
  const [error, setError] = useState<{
    readonly code: string;
    readonly message: string;
    readonly recoverable: boolean;
  } | null>(null);
  const [sourceLoadError, setSourceLoadError] = useState<string | null>(null);
  const [generatedLoadError, setGeneratedLoadError] = useState<string | null>(
    null,
  );
  const [reloadNonce, setReloadNonce] = useState(0);

  const generationTokenRef = useRef(0);
  const sourceAutoRefreshCountRef = useRef(0);
  const generatedAutoRefreshCountRef = useRef(0);
  const sourceRefreshInFlightRef = useRef<Promise<void> | null>(null);
  const generatedRefreshInFlightRef = useRef<Promise<void> | null>(null);
  const onExpiredRef = useRef(onSessionExpired);

  useEffect(() => {
    onExpiredRef.current = onSessionExpired;
  }, [onSessionExpired]);

  const clearPrivateState = useCallback(() => {
    setSourceUrl(null);
    setGeneratedUrl(null);
    setComparison(null);
  }, []);

  useEffect(() => {
    const token = generationTokenRef.current + 1;
    generationTokenRef.current = token;
    sourceAutoRefreshCountRef.current = 0;
    generatedAutoRefreshCountRef.current = 0;
    sourceRefreshInFlightRef.current = null;
    generatedRefreshInFlightRef.current = null;

    const controller = new AbortController();

    const loadAll = async () => {
      setIsLoading(true);
      setError(null);
      setSourceLoadError(null);
      setGeneratedLoadError(null);
      clearPrivateState();

      try {
        const [compRes, genImgRes] = await Promise.all([
          getDesignComparison({
            projectId,
            roomId,
            designId,
            signal: controller.signal,
          }),
          getDesignImageUrl({
            projectId,
            roomId,
            designId,
            signal: controller.signal,
          }),
        ]);

        if (controller.signal.aborted || generationTokenRef.current !== token) {
          return;
        }

        if (compRes.design.availability_status !== "available") {
          setComparison(compRes);
          setError({
            code: "DESIGN_UNAVAILABLE",
            message:
              "This generated design is restricted or no longer available for display.",
            recoverable: false,
          });
          return;
        }

        setComparison(compRes);

        if (
          compRes.source_image.availability === "available" &&
          isSafePrivateImageUrl(compRes.source_image.signed_url)
        ) {
          setSourceUrl(compRes.source_image.signed_url);
        } else {
          setSourceUrl(null);
        }

        if (isSafePrivateImageUrl(genImgRes.signed_url)) {
          setGeneratedUrl(genImgRes.signed_url);
        } else {
          setGeneratedLoadError(
            "Received an invalid signed image link for the generated design.",
          );
        }
      } catch (err) {
        if (
          controller.signal.aborted ||
          generationTokenRef.current !== token ||
          (err instanceof DOMException && err.name === "AbortError")
        ) {
          return;
        }
        if (err instanceof DesignerApiClientError) {
          if (err.details.status === 401) {
            clearPrivateState();
            onExpiredRef.current();
            setError({
              code: "UNAUTHORIZED",
              message: "Your session expired. Sign in again to view private images.",
              recoverable: false,
            });
            return;
          }
          if (err.details.status === 403 || err.details.status === 404) {
            clearPrivateState();
            setError({
              code: err.details.code,
              message:
                "This design could not be found, was deleted, or is restricted by publication policy.",
              recoverable: false,
            });
            return;
          }
          setError({
            code: err.details.code,
            message: err.details.message,
            recoverable: err.details.status >= 500 || err.details.status === 0,
          });
        } else {
          setError({
            code: "NETWORK_ERROR",
            message: "Unable to load this design comparison right now.",
            recoverable: true,
          });
        }
      } finally {
        if (generationTokenRef.current === token) {
          setIsLoading(false);
        }
      }
    };

    void loadAll();
    return () => {
      controller.abort();
    };
  }, [clearPrivateState, designId, projectId, reloadNonce, roomId]);

  const performSourceRefresh = useCallback(
    async (isManual: boolean) => {
      if (sourceRefreshInFlightRef.current) {
        return sourceRefreshInFlightRef.current;
      }
      if (!isManual && sourceAutoRefreshCountRef.current >= MAX_SIGNED_URL_REFRESH_ATTEMPTS) {
        setSourceUrl(null);
        setSourceLoadError(
          "The original photo link expired or failed to load. Refresh the link to retry.",
        );
        return;
      }

      if (!isManual) {
        sourceAutoRefreshCountRef.current += 1;
      }
      const token = generationTokenRef.current;
      setIsRefreshingSource(true);
      setSourceLoadError(null);

      const promise = (async () => {
        try {
          const res = await getDesignSourceImageUrl({
            projectId,
            roomId,
            designId,
          });
          if (generationTokenRef.current !== token) {
            return;
          }
          if (isSafePrivateImageUrl(res.signed_url)) {
            setSourceUrl(res.signed_url);
          } else {
            setSourceUrl(null);
            setSourceLoadError("Received an invalid signed source image link.");
          }
        } catch (err) {
          if (generationTokenRef.current !== token) {
            return;
          }
          if (
            err instanceof DesignerApiClientError &&
            err.details.status === 401
          ) {
            clearPrivateState();
            onExpiredRef.current();
            return;
          }
          setSourceUrl(null);
          setSourceLoadError(
            err instanceof DesignerApiClientError && err.details.status === 404
              ? "The historical source photograph revision is no longer available."
              : "Could not refresh the original room photograph link.",
          );
        } finally {
          if (generationTokenRef.current === token) {
            setIsRefreshingSource(false);
          }
          sourceRefreshInFlightRef.current = null;
        }
      })();

      sourceRefreshInFlightRef.current = promise;
      return promise;
    },
    [clearPrivateState, designId, projectId, roomId],
  );

  const performGeneratedRefresh = useCallback(
    async (isManual: boolean) => {
      if (generatedRefreshInFlightRef.current) {
        return generatedRefreshInFlightRef.current;
      }
      if (
        !isManual &&
        generatedAutoRefreshCountRef.current >= MAX_SIGNED_URL_REFRESH_ATTEMPTS
      ) {
        setGeneratedUrl(null);
        setGeneratedLoadError(
          "The generated design link expired or failed to load. Refresh the link to retry.",
        );
        return;
      }

      if (!isManual) {
        generatedAutoRefreshCountRef.current += 1;
      }
      const token = generationTokenRef.current;
      setIsRefreshingGenerated(true);
      setGeneratedLoadError(null);

      const promise = (async () => {
        try {
          const res = await getDesignImageUrl({
            projectId,
            roomId,
            designId,
          });
          if (generationTokenRef.current !== token) {
            return;
          }
          if (isSafePrivateImageUrl(res.signed_url)) {
            setGeneratedUrl(res.signed_url);
          } else {
            setGeneratedUrl(null);
            setGeneratedLoadError("Received an invalid signed design image link.");
          }
        } catch (err) {
          if (generationTokenRef.current !== token) {
            return;
          }
          if (
            err instanceof DesignerApiClientError &&
            err.details.status === 401
          ) {
            clearPrivateState();
            onExpiredRef.current();
            return;
          }
          setGeneratedUrl(null);
          setGeneratedLoadError(
            err instanceof DesignerApiClientError && err.details.status === 404
              ? "This generated design is no longer available."
              : "Could not refresh the generated design link.",
          );
        } finally {
          if (generationTokenRef.current === token) {
            setIsRefreshingGenerated(false);
          }
          generatedRefreshInFlightRef.current = null;
        }
      })();

      generatedRefreshInFlightRef.current = promise;
      return promise;
    },
    [clearPrivateState, designId, projectId, roomId],
  );

  return {
    comparison,
    sourceUrl,
    generatedUrl,
    isLoading,
    isRefreshingSource,
    isRefreshingGenerated,
    error,
    sourceLoadError,
    generatedLoadError,
    reloadComparison: () => setReloadNonce((n) => n + 1),
    handleSourceImageError: () => void performSourceRefresh(false),
    handleGeneratedImageError: () => void performGeneratedRefresh(false),
    refreshSourceUrlManual: () => {
      sourceAutoRefreshCountRef.current = 0;
      void performSourceRefresh(true);
    },
    refreshGeneratedUrlManual: () => {
      generatedAutoRefreshCountRef.current = 0;
      void performGeneratedRefresh(true);
    },
  };
}
