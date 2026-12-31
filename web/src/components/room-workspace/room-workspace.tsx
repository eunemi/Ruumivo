"use client";

import Link from "next/link";
import { FormError } from "@/components/auth/form-error";
import { ContinueRoomJourneyCard } from "@/components/room-workspace/continue-room-journey-card";
import { RoomBudgetOverview } from "@/components/room-workspace/room-budget-overview";
import {
  RoomContextProvider,
  useRoomContext,
} from "@/components/room-workspace/room-context-provider";
import { RoomDesignOverview } from "@/components/room-workspace/room-design-overview";
import { RoomFurnitureSummary } from "@/components/room-workspace/room-furniture-summary";
import { RoomJourneyNavigation } from "@/components/room-workspace/room-journey-navigation";
import { RoomProgressSummary } from "@/components/room-workspace/room-progress-summary";
import { RoomShoppingOverview } from "@/components/room-workspace/room-shopping-overview";
import { WorkspaceAvailabilityNotice } from "@/components/room-workspace/workspace-availability-notice";
import { Badge, Button } from "@/components/ui";
import { getRoomTypeLabel } from "@/lib/designer/constants";
import type { RoomWorkspacePageData } from "@/types/room-workspace";

export interface RoomWorkspaceProps {
  readonly data: RoomWorkspacePageData;
}

function RoomWorkspaceInner() {
  const {
    summary,
    backendConnected,
    liveSummaryUnavailableReason,
    activeSection,
    isRefreshing,
    refreshError,
    refreshSummary,
  } = useRoomContext();
  const { room } = summary;

  return (
    <div className="space-y-6">
      <header className="flex flex-col justify-between gap-4 border-b border-border pb-6 sm:flex-row sm:items-end">
        <div className="space-y-2">
          <nav aria-label="Breadcrumb" className="type-caption text-muted-foreground">
            <ol className="flex flex-wrap items-center gap-2">
              <li>
                <Link href="/dashboard" className="hover:text-foreground hover:underline">
                  Dashboard
                </Link>
              </li>
              <li aria-hidden="true">/</li>
              <li>
                <Link href="/designer" className="hover:text-foreground hover:underline">
                  Rooms
                </Link>
              </li>
              <li aria-hidden="true">/</li>
              <li className="font-medium text-foreground">{room.room_name}</li>
            </ol>
          </nav>
          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="type-h1 text-foreground">{room.room_name}</h1>
            <Badge variant={room.project_status === "archived" ? "warning" : "success"}>
              {room.project_status}
            </Badge>
          </div>
          <p className="type-body-sm text-muted-foreground">
            {room.project_title} · {getRoomTypeLabel(room.room_type)} · Unified Design-to-Shop Workspace
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Badge variant={backendConnected ? "success" : "warning"}>
            {backendConnected ? "Live Summary Connected" : "Partial RLS Mode"}
          </Badge>
          <Button
            variant="outline"
            size="sm"
            disabled={isRefreshing}
            onClick={() => void refreshSummary()}
            className="rounded-[4px]"
          >
            {isRefreshing ? "Refreshing..." : "Refresh Status"}
          </Button>
        </div>
      </header>

      {liveSummaryUnavailableReason ? (
        <WorkspaceAvailabilityNotice
          title="Aggregated Backend Status"
          state="unavailable"
          message={liveSummaryUnavailableReason}
        />
      ) : null}

      {refreshError ? (
        <FormError title="Unable to refresh workspace" message={refreshError} />
      ) : null}

      <RoomJourneyNavigation />

      {activeSection === "overview" ? (
        <div className="space-y-6">
          <ContinueRoomJourneyCard />
          <div className="grid gap-6 lg:grid-cols-2">
            <RoomDesignOverview />
            <RoomFurnitureSummary />
            <RoomBudgetOverview />
            <RoomShoppingOverview />
          </div>
          <RoomProgressSummary />
        </div>
      ) : null}

      {activeSection === "room_photo" ||
      activeSection === "ai_designer" ||
      activeSection === "saved_designs" ||
      activeSection === "customize" ? (
        <div className="space-y-6">
          <RoomDesignOverview />
          <ContinueRoomJourneyCard />
        </div>
      ) : null}

      {activeSection === "furniture_discovery" ? (
        <div className="space-y-6">
          <RoomFurnitureSummary />
          <ContinueRoomJourneyCard />
        </div>
      ) : null}

      {activeSection === "budget_planner" ? (
        <div className="space-y-6">
          <RoomBudgetOverview />
          <ContinueRoomJourneyCard />
        </div>
      ) : null}

      {activeSection === "shopping_list" ? (
        <div className="space-y-6">
          <RoomShoppingOverview />
          <ContinueRoomJourneyCard />
        </div>
      ) : null}
    </div>
  );
}

/**
 * Unified protected Design-to-Shop Room Workspace (`/projects/[projectId]/rooms/[roomId]`).
 * Composes existing Ruumivo modules without duplicating business logic or using browser storage.
 */
export function RoomWorkspace({ data }: RoomWorkspaceProps) {
  return (
    <RoomContextProvider initialData={data}>
      <RoomWorkspaceInner />
    </RoomContextProvider>
  );
}
