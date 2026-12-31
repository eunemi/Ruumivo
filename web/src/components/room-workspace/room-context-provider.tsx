"use client";

import {
  createContext,
  useCallback,
  useContext,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import type {
  RoomWorkspacePageData,
  RoomWorkspaceSectionId,
  RoomWorkspaceSummaryResponse,
} from "@/types/room-workspace";

export interface RoomContextValue {
  readonly summary: RoomWorkspaceSummaryResponse;
  readonly backendConnected: boolean;
  readonly liveSummaryUnavailableReason: string | null;
  readonly activeSection: RoomWorkspaceSectionId;
  readonly setActiveSection: (section: RoomWorkspaceSectionId) => void;
  readonly isRefreshing: boolean;
  readonly refreshError: string | null;
  readonly refreshSummary: () => Promise<void>;
}

const RoomContext = createContext<RoomContextValue | null>(null);

export interface RoomContextProviderProps {
  readonly initialData: RoomWorkspacePageData;
  readonly children: ReactNode;
}

/**
 * Authoritative in-memory React context for the unified room workspace.
 * Never persists private room data, budgets, or workflow records in browser storage.
 */
export function RoomContextProvider({
  initialData,
  children,
}: RoomContextProviderProps) {
  const [summary, setSummary] = useState<RoomWorkspaceSummaryResponse>(
    initialData.summary,
  );
  const [backendConnected, setBackendConnected] = useState(
    initialData.backendConnected,
  );
  const [liveSummaryUnavailableReason, setLiveSummaryUnavailableReason] =
    useState<string | null>(initialData.liveSummaryUnavailableReason);
  const [activeSection, setActiveSection] =
    useState<RoomWorkspaceSectionId>("overview");
  const [isRefreshing, setIsRefreshing] = useState(false);
  const [refreshError, setRefreshError] = useState<string | null>(null);

  const refreshSummary = useCallback(async () => {
    const projectId = summary.room.project_id;
    const roomId = summary.room.room_id;
    setIsRefreshing(true);
    setRefreshError(null);
    try {
      const res = await fetch(
        `/api/projects/${encodeURIComponent(projectId)}/rooms/${encodeURIComponent(roomId)}/workspace-summary`,
        { cache: "no-store" },
      );
      if (!res.ok) {
        setBackendConnected(false);
        setRefreshError(
          res.status === 503
            ? "Aggregated backend service is currently unavailable. Showing last verified snapshot."
            : "Could not refresh the room workspace summary right now.",
        );
        return;
      }
      const next = (await res.json()) as RoomWorkspaceSummaryResponse;
      setSummary(next);
      setBackendConnected(true);
      setLiveSummaryUnavailableReason(null);
    } catch {
      setRefreshError("Unable to reach the workspace summary service.");
    } finally {
      setIsRefreshing(false);
    }
  }, [summary.room.project_id, summary.room.room_id]);

  const value = useMemo<RoomContextValue>(
    () => ({
      summary,
      backendConnected,
      liveSummaryUnavailableReason,
      activeSection,
      setActiveSection,
      isRefreshing,
      refreshError,
      refreshSummary,
    }),
    [
      summary,
      backendConnected,
      liveSummaryUnavailableReason,
      activeSection,
      isRefreshing,
      refreshError,
      refreshSummary,
    ],
  );

  return <RoomContext.Provider value={value}>{children}</RoomContext.Provider>;
}

export function useRoomContext(): RoomContextValue {
  const ctx = useContext(RoomContext);
  if (!ctx) {
    throw new Error("useRoomContext must be used inside RoomContextProvider.");
  }
  return ctx;
}
