"use client";

import Link from "next/link";
import { ArrowRightIcon } from "@/components/dashboard/dashboard-icons";
import { useRoomContext } from "@/components/room-workspace/room-context-provider";
import { WorkspaceAvailabilityNotice } from "@/components/room-workspace/workspace-availability-notice";
import { Badge, Card, buttonVariants } from "@/components/ui";

/**
 * Displays revision-scoped furniture discovery, outdated association warnings,
 * and wishlist summary. Never transfers coordinates silently across revisions.
 */
export function RoomFurnitureSummary() {
  const { summary } = useRoomContext();
  const { room, design_summary, customization_summary, furniture_discovery_summary, wishlist_summary, module_availability } = summary;
  const designId = design_summary?.selected_design_id ?? design_summary?.latest_design_id ?? null;
  const designHref = designId ? `/projects/${room.project_id}/rooms/${room.room_id}/designs/${designId}` : null;
  const staleWarning = Boolean(
    customization_summary?.stale_selection_warning ||
      furniture_discovery_summary?.selected_revision_matches_current === false,
  );
  const discMod = module_availability.furniture_discovery;
  const wishMod = module_availability.wishlist;

  return (
    <Card padding="md" elevation="sm" className="space-y-4 bg-surface">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="space-y-1">
          <p className="type-label text-primary">Furniture &amp; Wishlist</p>
          <h2 className="type-h3 text-foreground">Matched Furniture &amp; Saved Favorites</h2>
        </div>
        {staleWarning ? <Badge variant="warning">Revision Changed</Badge> : null}
      </div>

      {staleWarning ? (
        <div
          role="alert"
          className="space-y-1 rounded-xl border border-warning/40 bg-warning-surface/70 px-4 py-3 text-xs text-warning-foreground"
        >
          <p className="font-semibold">
            Selected design revision changed — review furniture associations before replacing selections.
          </p>
          <p>
            Existing wishlist items, budget plans, and shopping lists remain preserved. Coordinates are never copied silently between revisions.
          </p>
        </div>
      ) : null}

      <dl className="grid grid-cols-2 gap-3">
        <div className="rounded-lg border border-border bg-background/60 p-3">
          <dt className="text-[11px] text-muted-foreground">Recognized Objects</dt>
          <dd className="font-sans text-lg font-semibold text-foreground tabular-nums">
            {furniture_discovery_summary
              ? furniture_discovery_summary.recognized_object_count
              : "Unavailable"}
          </dd>
        </div>
        <div className="rounded-lg border border-border bg-background/60 p-3">
          <dt className="text-[11px] text-muted-foreground">Matched to Catalogue</dt>
          <dd className="font-sans text-lg font-semibold text-foreground tabular-nums">
            {furniture_discovery_summary
              ? furniture_discovery_summary.matched_object_count
              : "Unavailable"}
          </dd>
        </div>
        <div className="rounded-lg border border-border bg-background/60 p-3">
          <dt className="text-[11px] text-muted-foreground">Wishlist Items</dt>
          <dd className="font-sans text-lg font-semibold text-foreground tabular-nums">
            {wishlist_summary ? wishlist_summary.total_saved_items : "Unavailable"}
          </dd>
        </div>
        <div className="rounded-lg border border-border bg-background/60 p-3">
          <dt className="text-[11px] text-muted-foreground">Outdated Links</dt>
          <dd className="font-sans text-lg font-semibold text-foreground tabular-nums">
            {furniture_discovery_summary
              ? furniture_discovery_summary.outdated_association_count
              : "Unavailable"}
          </dd>
        </div>
      </dl>

      {discMod && discMod.state !== "ready" ? (
        <WorkspaceAvailabilityNotice title="Furniture Discovery" state={discMod.state} message={discMod.message} />
      ) : null}
      {wishMod && wishMod.state !== "ready" ? (
        <WorkspaceAvailabilityNotice title="Wishlist" state={wishMod.state} message={wishMod.message} />
      ) : null}

      <div className="flex flex-wrap gap-2">
        <Link href="/furniture/search" className={buttonVariants({ variant: "primary", size: "sm" })}>
          <span>Browse Catalogue</span>
          <ArrowRightIcon />
        </Link>
        {designHref ? (
          <Link href={designHref} className={buttonVariants({ variant: "outline", size: "sm" })}>
            <span>View Matched Hotspots</span>
          </Link>
        ) : null}
        <Link href="/wishlist" className={buttonVariants({ variant: "outline", size: "sm" })}>
          <span>Open Wishlist</span>
        </Link>
      </div>
    </Card>
  );
}
