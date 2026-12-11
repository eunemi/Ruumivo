import Link from "next/link";
import {
  ArrowRightIcon,
  DashboardIcon,
} from "@/components/dashboard/dashboard-icons";
import { Badge, Card, buttonVariants } from "@/components/ui";

/**
 * Editorial placeholder cards preparing Recent and Saved AI Design sections
 * without inventing mock redesign thumbnails before generation storage exists.
 */
export function RecentAndSavedDesigns() {
  return (
    <section
      aria-labelledby="designs-workspace-heading"
      className="space-y-5"
    >
      <div className="space-y-1">
        <h2 id="designs-workspace-heading" className="type-h2 text-foreground">
          Design Studio Archive
        </h2>
        <p className="type-body-sm text-muted-foreground">
          Your AI room transformations and saved design concepts will organize
          here as studio capabilities launch.
        </p>
      </div>

      <div className="grid gap-5 lg:grid-cols-2">
        <Card
          as="article"
          padding="md"
          elevation="none"
          className="flex flex-col justify-between gap-5 bg-surface"
        >
          <div className="space-y-3">
            <div className="flex items-center justify-between gap-2">
              <div className="inline-flex size-10 items-center justify-center rounded-xl border border-border bg-secondary text-primary">
                <DashboardIcon name="designer" />
              </div>
              <Badge variant="neutral">Pending AI Studio</Badge>
            </div>

            <div className="space-y-1.5">
              <h3 className="type-h4 text-foreground">Recent Designs</h3>
              <p className="type-body-sm text-muted-foreground">
                Generated room makeovers paired with their matching furniture
                discoveries will appear here once AI generation is active.
              </p>
            </div>
          </div>

          <div className="border-t border-border pt-4">
            <span className="type-caption text-muted-foreground">
              Waiting on room redesign storage and job worker pipeline.
            </span>
          </div>
        </Card>

        <Card
          as="article"
          padding="md"
          elevation="none"
          className="flex flex-col justify-between gap-5 bg-surface"
        >
          <div className="space-y-3">
            <div className="flex items-center justify-between gap-2">
              <div className="inline-flex size-10 items-center justify-center rounded-xl border border-border bg-secondary text-primary">
                <DashboardIcon name="saved" />
              </div>
              <Badge variant="neutral">Upcoming Feature</Badge>
            </div>

            <div className="space-y-1.5">
              <h3 className="type-h4 text-foreground">Saved Designs</h3>
              <p className="type-body-sm text-muted-foreground">
                Curate and revisit your favorite before-and-after room
                concepts. Meanwhile, browse sample room transformations on our
                gallery.
              </p>
            </div>
          </div>

          <div className="border-t border-border pt-4">
            <Link
              href="/#transformations"
              className={buttonVariants({ variant: "outline", size: "sm" })}
            >
              <span>View Sample Transformations</span>
              <ArrowRightIcon />
            </Link>
          </div>
        </Card>
      </div>
    </section>
  );
}
