"use client";

import Link from "next/link";
import { ArrowRightIcon } from "@/components/dashboard/dashboard-icons";
import { useRoomContext } from "@/components/room-workspace/room-context-provider";
import { WorkspaceAvailabilityNotice } from "@/components/room-workspace/workspace-availability-notice";
import { Badge, Card, buttonVariants } from "@/components/ui";
import { getRoomTypeLabel } from "@/lib/designer/constants";

/**
 * Displays authoritative room metadata, original photo status, AI designs,
 * active background jobs, and revision history state without exposing storage paths.
 */
export function RoomDesignOverview() {
  const { summary } = useRoomContext();
  const { room, source_image, design_summary, customization_summary, active_jobs, module_availability } = summary;
  const baseRoom = `/projects/${room.project_id}/rooms/${room.room_id}`;
  const designerHref = `${baseRoom}/designer`;
  const designId = design_summary?.selected_design_id ?? design_summary?.latest_design_id ?? null;
  const designHref = designId ? `${baseRoom}/designs/${designId}` : null;
  const customizeHref = designId ? `${baseRoom}/designs/${designId}/customize` : null;

  const aiMod = module_availability.ai_designer;
  const custMod = module_availability.customization;

  return (
    <Card padding="md" elevation="sm" className="space-y-4 bg-surface">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <p className="type-label text-primary">Room &amp; Design State</p>
          <h2 className="type-h3 text-foreground">{room.room_name}</h2>
          <p className="type-caption text-muted-foreground">
            {getRoomTypeLabel(room.room_type)}
            {room.preferred_style_name ? ` · Style: ${room.preferred_style_name}` : " · Style not chosen yet"}
            {room.currency ? ` · Currency: ${room.currency}` : ""}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Badge variant={room.project_status === "archived" ? "warning" : "success"}>
            {room.project_status}
          </Badge>
          <Badge variant={source_image?.has_image ? "success" : "neutral"}>
            {source_image === null
              ? "Photo status unavailable"
              : source_image.has_image
                ? "Room Photo Ready"
                : "No Photo Yet"}
          </Badge>
        </div>
      </div>

      {active_jobs.length > 0 ? (
        <div
          role="status"
          className="rounded-xl border border-border bg-warning-surface/60 px-4 py-3 text-xs text-warning-foreground"
        >
          <strong>{active_jobs.length} active background job(s):</strong>{" "}
          {active_jobs.map((j) => `${j.job_type.replace(/_/g, " ")} (${j.status})`).join(", ")}. Open AI Room Designer to monitor status safely without resubmitting paid AI requests.
        </div>
      ) : null}

      <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <div className="rounded-lg border border-border bg-background/60 p-3">
          <dt className="text-[11px] text-muted-foreground">Generations</dt>
          <dd className="font-sans text-lg font-semibold text-foreground tabular-nums">
            {design_summary ? design_summary.total_generations : "Unavailable"}
          </dd>
        </div>
        <div className="rounded-lg border border-border bg-background/60 p-3">
          <dt className="text-[11px] text-muted-foreground">Available Designs</dt>
          <dd className="font-sans text-lg font-semibold text-foreground tabular-nums">
            {design_summary ? design_summary.available_design_count : "Unavailable"}
          </dd>
        </div>
        <div className="rounded-lg border border-border bg-background/60 p-3">
          <dt className="text-[11px] text-muted-foreground">Custom Revisions</dt>
          <dd className="font-sans text-lg font-semibold text-foreground tabular-nums">
            {customization_summary ? customization_summary.revision_count : "Unavailable"}
          </dd>
        </div>
        <div className="rounded-lg border border-border bg-background/60 p-3">
          <dt className="text-[11px] text-muted-foreground">Current Revision</dt>
          <dd className="font-sans text-lg font-semibold text-foreground tabular-nums">
            {customization_summary?.current_revision_number
              ? `#${customization_summary.current_revision_number}`
              : customization_summary
                ? "None"
                : "Unavailable"}
          </dd>
        </div>
      </dl>

      {aiMod && aiMod.state !== "ready" ? (
        <WorkspaceAvailabilityNotice
          title="AI Room Designer"
          state={aiMod.state}
          message={aiMod.message}
        />
      ) : null}
      {custMod && custMod.state !== "ready" ? (
        <WorkspaceAvailabilityNotice
          title="Room Customization"
          state={custMod.state}
          message={custMod.message}
        />
      ) : null}

      <div className="flex flex-wrap gap-2">
        <Link href={designerHref} className={buttonVariants({ variant: "primary", size: "sm" })}>
          <span>{room.project_status === "archived" ? "View Designer History" : "Open AI Designer"}</span>
          <ArrowRightIcon />
        </Link>
        {designHref ? (
          <Link href={designHref} className={buttonVariants({ variant: "outline", size: "sm" })}>
            <span>Compare Latest Design</span>
          </Link>
        ) : null}
        {customizeHref ? (
          <Link href={customizeHref} className={buttonVariants({ variant: "outline", size: "sm" })}>
            <span>Customize &amp; History</span>
          </Link>
        ) : null}
      </div>
    </Card>
  );
}
