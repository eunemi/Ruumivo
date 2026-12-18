import Link from "next/link";
import { FormStatus } from "@/components/auth/form-status";
import { Badge } from "@/components/ui";
import { getRoomTypeLabel } from "@/lib/designer/constants";
import type {
  DesignerProjectContext,
  DesignerRoomContext,
  DesignerStyleOption,
} from "@/types/designer";

export interface DesignerHeaderProps {
  readonly project: DesignerProjectContext;
  readonly room: DesignerRoomContext;
  readonly savedStyle: DesignerStyleOption | null;
  readonly backendConfigured: boolean;
}

function formatSavedBudget(room: DesignerRoomContext): string | null {
  if (!room.budgetMin && !room.budgetMax) {
    return null;
  }
  const formatter = (val: string) => `${room.currency} ${val}`;
  if (room.budgetMin && room.budgetMax) {
    return `${formatter(room.budgetMin)} – ${formatter(room.budgetMax)}`;
  }
  if (room.budgetMin) {
    return `From ${formatter(room.budgetMin)}`;
  }
  return `Up to ${formatter(room.budgetMax as string)}`;
}

/**
 * Editorial context header displaying real authorized project/room data and navigation.
 */
export function DesignerHeader({
  project,
  room,
  savedStyle,
  backendConfigured,
}: DesignerHeaderProps) {
  const isArchived = project.status === "archived";
  const savedBudgetLabel = formatSavedBudget(room);

  return (
    <header className="space-y-4 border-b border-border pb-6">
      <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
        <Link
          href="/designer"
          className="rounded-sm font-medium text-primary underline-offset-4 transition-colors hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
        >
          ← Choose Another Room
        </Link>
        <span aria-hidden="true">·</span>
        <Link
          href="/dashboard"
          className="rounded-sm transition-colors hover:text-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
        >
          Dashboard
        </Link>
      </div>

      <div className="flex flex-col justify-between gap-4 md:flex-row md:items-end">
        <div className="min-w-0 space-y-2">
          <p className="type-label text-primary">{project.title}</p>
          <h1 className="type-h1 text-foreground">{room.name}</h1>
          <p className="type-body-sm max-w-2xl text-muted-foreground">
            Configure your interior style, palette, budget, and preservation
            preferences for this room. Architectural boundaries remain preserved
            by platform policy.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Badge variant="neutral">{getRoomTypeLabel(room.roomType)}</Badge>
          {savedStyle ? (
            <Badge variant={savedStyle.isActive ? "neutral" : "warning"}>
              {savedStyle.isActive
                ? `Saved: ${savedStyle.name}`
                : `Retired Style: ${savedStyle.name}`}
            </Badge>
          ) : null}
          {savedBudgetLabel ? (
            <Badge variant="neutral" className="tabular-nums">
              {savedBudgetLabel}
            </Badge>
          ) : null}
          <Badge variant={isArchived ? "warning" : "success"}>
            {isArchived ? "Archived · Read-Only" : project.status === "draft" ? "Draft Project" : "Active Project"}
          </Badge>
        </div>
      </div>

      {isArchived ? (
        <FormStatus
          tone="warning"
          title="Archived project — read-only mode"
          message="This project is archived. You can view saved photographs, generation history, and available designs, but uploading photos or starting new generations is disabled."
        />
      ) : null}

      {!backendConfigured ? (
        <FormStatus
          tone="warning"
          title="Generation backend not configured"
          message="RUUMIVO_API_BASE_URL is not configured in this environment. Room photograph uploads, generation submission, and live status polling are disabled until connected."
        />
      ) : null}
    </header>
  );
}
