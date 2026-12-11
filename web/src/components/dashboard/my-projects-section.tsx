import Link from "next/link";
import { FormError } from "@/components/auth/form-error";
import {
  ArrowRightIcon,
  DashboardIcon,
} from "@/components/dashboard/dashboard-icons";
import { DashboardRetryButton } from "@/components/dashboard/dashboard-retry-button";
import { Badge, Card, buttonVariants } from "@/components/ui";
import { formatProjectUpdatedAt } from "@/lib/dashboard/formatters";
import { cn } from "@/lib/cn";
import type {
  DashboardProjectSummary,
  DashboardProjectsLoadState,
  ProjectStatus,
} from "@/types/dashboard";

export interface MyProjectsSectionProps {
  readonly projectsState: DashboardProjectsLoadState;
}

const STATUS_DISPLAY: Record<
  ProjectStatus,
  { readonly label: string; readonly variant: "success" | "neutral" | "warning" }
> = {
  active: { label: "Active", variant: "success" },
  draft: { label: "Draft", variant: "neutral" },
  archived: { label: "Archived", variant: "warning" },
};

function ArchitecturalWireframe({ className }: { readonly className?: string }) {
  return (
    <svg
      width="84"
      height="58"
      viewBox="0 0 84 58"
      fill="none"
      aria-hidden="true"
      className={cn("text-border-strong", className)}
    >
      <rect
        x="6"
        y="8"
        width="72"
        height="42"
        rx="4"
        stroke="currentColor"
        strokeWidth="1.25"
      />
      <path
        d="M6 39L22 27H62L78 39"
        stroke="currentColor"
        strokeWidth="1.25"
        strokeLinejoin="round"
      />
      <path
        d="M22 8V27M62 8V27"
        stroke="currentColor"
        strokeWidth="1.25"
      />
      <rect
        x="30"
        y="13"
        width="24"
        height="11"
        rx="1.5"
        stroke="currentColor"
        strokeWidth="1.25"
      />
    </svg>
  );
}

function ProjectCard({ project }: { readonly project: DashboardProjectSummary }) {
  const statusMeta = STATUS_DISPLAY[project.status];
  const roomCountLabel =
    project.roomCount === 1 ? "1 room" : `${project.roomCount} rooms`;

  return (
    <Card
      as="article"
      padding="none"
      elevation="sm"
      className="flex flex-col justify-between overflow-hidden bg-surface"
    >
      <div className="flex h-36 flex-col items-center justify-center gap-2 border-b border-border bg-secondary/75 px-4">
        <ArchitecturalWireframe />
        <span className="type-caption text-muted-foreground">
          Room cover preview available after upload
        </span>
      </div>

      <div className="flex flex-1 flex-col justify-between gap-4 p-5 sm:p-6">
        <div className="space-y-2.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <Badge variant={statusMeta.variant}>{statusMeta.label}</Badge>
            <span className="type-caption text-muted-foreground tabular-nums">
              {roomCountLabel}
            </span>
          </div>

          <h3 className="type-h4 text-foreground">{project.title}</h3>

          {project.description ? (
            <p className="type-body-sm line-clamp-2 text-muted-foreground">
              {project.description}
            </p>
          ) : (
            <p className="type-body-sm text-muted-foreground">
              No design brief notes added yet.
            </p>
          )}
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border pt-3.5">
          <span className="type-caption text-muted-foreground tabular-nums">
            Updated {formatProjectUpdatedAt(project.updatedAt)}
          </span>
          <button
            type="button"
            aria-disabled="true"
            title="Individual project workspaces (/projects) coming in an upcoming phase"
            aria-label={`Open ${project.title} — Coming soon`}
            className="inline-flex cursor-not-allowed items-center gap-1.5 font-sans text-xs font-medium text-muted-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
          >
            <span>Open Project</span>
            <span className="rounded-full border border-border bg-background px-2 py-0.5 text-[10px]">
              Soon
            </span>
          </button>
        </div>
      </div>
    </Card>
  );
}

/**
 * Displays recent RLS-authorized user projects, an editorial empty state, or safe database error recovery.
 */
export function MyProjectsSection({ projectsState }: MyProjectsSectionProps) {
  return (
    <section aria-labelledby="your-projects-heading" className="space-y-5">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-end">
        <div className="space-y-1">
          <h2 id="your-projects-heading" className="type-h2 text-foreground">
            Your Projects
          </h2>
          <p className="type-body-sm text-muted-foreground">
            Pick up where you left off and continue shaping your spaces.
          </p>
        </div>

        <button
          type="button"
          aria-disabled="true"
          title="All projects directory (/projects) coming in an upcoming phase"
          aria-label="All Projects — Coming soon"
          className={cn(
            buttonVariants({ variant: "ghost", size: "sm" }),
            "cursor-not-allowed self-start text-muted-foreground sm:self-auto",
          )}
        >
          <span>View All Projects</span>
          <span className="rounded-full border border-border bg-surface px-2 py-0.5 text-[10px]">
            Soon
          </span>
        </button>
      </div>

      {projectsState.status === "error" ? (
        <Card padding="md" elevation="none" className="space-y-4 bg-surface">
          <FormError
            title="Could not load projects"
            message={projectsState.message}
          />
          <div>
            <DashboardRetryButton />
          </div>
        </Card>
      ) : projectsState.projects.length === 0 ? (
        <Card
          padding="lg"
          elevation="none"
          className="flex flex-col items-center justify-center gap-5 bg-surface text-center"
        >
          <div className="flex size-20 items-center justify-center rounded-2xl border border-border bg-secondary/70">
            <ArchitecturalWireframe className="h-12 w-16" />
          </div>

          <div className="max-w-md space-y-2">
            <h3 className="type-h4 text-foreground">
              Your first masterpiece awaits.
            </h3>
            <p className="type-body-sm text-muted-foreground">
              No room projects have been saved yet. Once the studio launches,
              your room briefs and redesigns will live right here.
            </p>
          </div>

          <div className="flex flex-wrap items-center justify-center gap-3">
            <button
              type="button"
              aria-disabled="true"
              title="AI Room Designer (/studio) coming in an upcoming phase"
              aria-label="Create New Design — Coming soon"
              className={cn(
                buttonVariants({ variant: "primary", size: "md" }),
                "cursor-not-allowed gap-2 opacity-90",
              )}
            >
              <DashboardIcon name="designer" />
              <span>Create New Design</span>
              <span className="rounded-full bg-primary-foreground/18 px-2 py-0.5 text-[11px] font-medium text-primary-foreground">
                Soon
              </span>
            </button>

            <Link
              href="/#explore-styles"
              className={buttonVariants({ variant: "outline", size: "md" })}
            >
              <span>Explore Interior Styles</span>
              <ArrowRightIcon />
            </Link>
          </div>
        </Card>
      ) : (
        <div className="grid gap-5 md:grid-cols-2">
          {projectsState.projects.map((project) => (
            <ProjectCard key={project.id} project={project} />
          ))}
        </div>
      )}
    </section>
  );
}
