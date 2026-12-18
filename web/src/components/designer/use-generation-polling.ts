"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  DesignerApiClientError,
  getGenerationStatus,
} from "@/lib/designer/api-client";
import { WORKFLOW_STAGE_META } from "@/lib/designer/status-presentation";
import {
  getNextPollDelayMs,
  isTerminalJobStatus,
} from "@/lib/designer/validation";
import type { GenerationStatusResponse, WorkflowStage } from "@/types/designer";

export interface UseGenerationPollingParams {
  readonly projectId: string;
  readonly roomId: string;
  readonly generationId: string | null;
  readonly enabled: boolean;
  readonly onTerminalStatus?: (status: GenerationStatusResponse) => void;
  readonly onSessionExpired?: () => void;
}

export interface UseGenerationPollingResult {
  readonly status: GenerationStatusResponse | null;
  readonly isPolling: boolean;
  readonly pollError: string | null;
  readonly announcement: string;
  readonly refreshNow: () => void;
  readonly applyStatusSnapshot: (snapshot: GenerationStatusResponse) => void;
}

/**
 * Polls authenticated generation status with bounded backoff (2s -> 4s -> 8s -> 15s cap),
 * Retry-After compliance, overlapping-request prevention, visibility throttling,
 * unmount abort cleanup, and stage-transition-only screen-reader announcements.
 */
export function useGenerationPolling({
  projectId,
  roomId,
  generationId,
  enabled,
  onTerminalStatus,
  onSessionExpired,
}: UseGenerationPollingParams): UseGenerationPollingResult {
  const [status, setStatus] = useState<GenerationStatusResponse | null>(null);
  const [isPolling, setIsPolling] = useState(false);
  const [pollError, setPollError] = useState<string | null>(null);
  const [announcement, setAnnouncement] = useState("");

  const inFlightRef = useRef(false);
  const abortRef = useRef<AbortController | null>(null);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const pollAttemptRef = useRef(0);
  const terminalNotifiedIdRef = useRef<string | null>(null);
  const lastAnnouncedKeyRef = useRef<string>("");

  const onTerminalRef = useRef(onTerminalStatus);
  const onExpiredRef = useRef(onSessionExpired);
  useEffect(() => {
    onTerminalRef.current = onTerminalStatus;
    onExpiredRef.current = onSessionExpired;
  }, [onSessionExpired, onTerminalStatus]);

  const clearScheduledTimer = useCallback(() => {
    if (timerRef.current !== null) {
      clearTimeout(timerRef.current);
      timerRef.current = null;
    }
  }, []);

  const announceTransition = useCallback((next: GenerationStatusResponse) => {
    const key = `${next.generation_id}:${next.status}:${next.current_stage}:${next.cancellation_requested}`;
    if (lastAnnouncedKeyRef.current === key) {
      return;
    }
    lastAnnouncedKeyRef.current = key;

    if (next.status === "succeeded") {
      setAnnouncement(
        next.design_availability === "available"
          ? "Design generation completed and your design is ready to view."
          : "Design generation completed.",
      );
      return;
    }
    if (next.status === "failed") {
      setAnnouncement(
        next.outcome_uncertain
          ? "Generation outcome is uncertain and requires reconciliation."
          : "Design generation failed.",
      );
      return;
    }
    if (next.status === "cancelled") {
      setAnnouncement("Design generation was cancelled.");
      return;
    }
    if (next.cancellation_requested) {
      setAnnouncement("Cancellation requested for the active generation.");
      return;
    }
    const stageMeta = WORKFLOW_STAGE_META[next.current_stage as WorkflowStage];
    if (stageMeta) {
      setAnnouncement(`Generation update: ${stageMeta.label}.`);
    }
  }, []);

  const applyStatusSnapshot = useCallback(
    (snapshot: GenerationStatusResponse) => {
      setStatus(snapshot);
      setPollError(null);
      announceTransition(snapshot);

      if (isTerminalJobStatus(snapshot.status)) {
        clearScheduledTimer();
        setIsPolling(false);
        if (terminalNotifiedIdRef.current !== snapshot.generation_id) {
          terminalNotifiedIdRef.current = snapshot.generation_id;
          onTerminalRef.current?.(snapshot);
        }
      }
    },
    [announceTransition, clearScheduledTimer],
  );

  const pollOnceRef = useRef<() => Promise<void>>(async () => {});

  const scheduleNext = useCallback(
    (retryAfterMs?: number) => {
      clearScheduledTimer();
      const hidden =
        typeof document !== "undefined" &&
        document.visibilityState === "hidden";
      const delay = getNextPollDelayMs(
        pollAttemptRef.current,
        retryAfterMs,
        hidden,
      );
      pollAttemptRef.current += 1;
      timerRef.current = setTimeout(() => {
        void pollOnceRef.current();
      }, delay);
    },
    [clearScheduledTimer],
  );

  const executePoll = useCallback(async () => {
    if (!generationId || !enabled || inFlightRef.current) {
      return;
    }

    inFlightRef.current = true;
    const controller = new AbortController();
    abortRef.current = controller;
    setIsPolling(true);

    try {
      const next = await getGenerationStatus({
        projectId,
        roomId,
        generationId,
        signal: controller.signal,
      });

      if (controller.signal.aborted) {
        return;
      }

      setStatus(next);
      setPollError(null);
      announceTransition(next);

      if (isTerminalJobStatus(next.status)) {
        clearScheduledTimer();
        setIsPolling(false);
        if (terminalNotifiedIdRef.current !== next.generation_id) {
          terminalNotifiedIdRef.current = next.generation_id;
          onTerminalRef.current?.(next);
        }
        return;
      }

      scheduleNext(undefined);
    } catch (error) {
      if (error instanceof DOMException && error.name === "AbortError") {
        return;
      }

      if (error instanceof DesignerApiClientError) {
        if (
          error.details.status === 401 ||
          error.details.status === 403
        ) {
          clearScheduledTimer();
          setIsPolling(false);
          setPollError(error.details.message);
          if (error.details.status === 401) {
            onExpiredRef.current?.();
          }
          return;
        }
        if (error.details.status === 404) {
          clearScheduledTimer();
          setIsPolling(false);
          setPollError(
            "This generation request could not be found or is no longer accessible.",
          );
          return;
        }
        setPollError(
          error.details.status === 429
            ? "Status polling slowed temporarily to respect server rate limits."
            : error.details.message,
        );
        scheduleNext(error.details.retryAfterMs);
        return;
      }

      setPollError("Temporary connection issue while checking generation status.");
      scheduleNext(undefined);
    } finally {
      inFlightRef.current = false;
      abortRef.current = null;
    }
  }, [
    announceTransition,
    clearScheduledTimer,
    enabled,
    generationId,
    projectId,
    roomId,
    scheduleNext,
  ]);

  useEffect(() => {
    pollOnceRef.current = executePoll;
  }, [executePoll]);

  const refreshNow = useCallback(() => {
    clearScheduledTimer();
    pollAttemptRef.current = 0;
    void executePoll();
  }, [clearScheduledTimer, executePoll]);

  useEffect(() => {
    pollAttemptRef.current = 0;
    terminalNotifiedIdRef.current = null;
    lastAnnouncedKeyRef.current = "";

    if (!generationId || !enabled) {
      clearScheduledTimer();
      abortRef.current?.abort();
      inFlightRef.current = false;
      return;
    }

    const kickOffTimer = setTimeout(() => {
      void executePoll();
    }, 0);

    const handleVisibilityChange = () => {
      if (
        typeof document !== "undefined" &&
        document.visibilityState === "visible" &&
        !terminalNotifiedIdRef.current
      ) {
        clearScheduledTimer();
        pollAttemptRef.current = 0;
        void executePoll();
      }
    };

    if (typeof document !== "undefined") {
      document.addEventListener("visibilitychange", handleVisibilityChange);
    }

    return () => {
      clearTimeout(kickOffTimer);
      clearScheduledTimer();
      abortRef.current?.abort();
      inFlightRef.current = false;
      if (typeof document !== "undefined") {
        document.removeEventListener(
          "visibilitychange",
          handleVisibilityChange,
        );
      }
    };
  }, [clearScheduledTimer, enabled, executePoll, generationId]);

  return {
    status: generationId && status?.generation_id === generationId ? status : null,
    isPolling: Boolean(generationId && enabled && isPolling),
    pollError,
    announcement,
    refreshNow,
    applyStatusSnapshot,
  };
}
