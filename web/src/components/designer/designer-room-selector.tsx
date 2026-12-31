import Link from "next/link";
import { FormError } from "@/components/auth/form-error";
import { FormStatus } from "@/components/auth/form-status";
import { ArrowRightIcon } from "@/components/dashboard/dashboard-icons";
import { Badge, Card, buttonVariants } from "@/components/ui";
import { getRoomTypeLabel } from "@/lib/designer/constants";
import type { DesignerRoomSelectionData } from "@/types/designer";

export interface DesignerRoomSelectorProps {
  readonly data: DesignerRoomSelectionData;
}

const PROJECT_STATUS_META = {
  active: { label: "Active", variant: "success" as const },
  draft: { label: "Draft", variant: "neutral" as const },
  archived: { label: "Archived", variant: "warning" as const },
};

/**
 * Authorized room entry point (/designer) listing real RLS-scoped projects and rooms.
 * Never fabricates project or room records and avoids duplicating project creation workflows.
 */
export function DesignerRoomSelector({ data }: DesignerRoomSelectorProps) {
  const totalRooms = data.projects.reduce(
    (sum, project) => sum + project.rooms.length,
    0,
  );

  return (
    <div className="space-y-8">
      <header className="space-y-2 border-b border-border pb-6">
        <p className="type-label text-primary">AI Room Designer</p>
        <h1 className="type-h1 text-foreground">Select a Room to Redesign</h1>
        <p className="type-body-lg max-w-2xl text-muted-foreground">
          Choose one of your saved rooms to configure preferences, review your
          photograph, and monitor AI design generations.
        </p>
      </header>

      {!data.backendConfigured ? (
        <FormStatus
          tone="warning"
          title="AI backend connection pending"
          message="The FastAPI generation service (RUUMIVO_API_BASE_URL) is not configured in this environment yet. You can open room workspaces to review saved settings, but uploads and generation submissions stay disabled until connected."
        />
      ) : null}

      {data.loadError ? (
        <Card padding="md" elevation="none" className="space-y-4 bg-surface">
          <FormError title="Could not load rooms" message={data.loadError} />
          <Link
            href="/dashboard"
            className={buttonVariants({ variant: "outline", size: "sm" })}
          >
            Return to Dashboard
          </Link>
        </Card>
      ) : totalRooms === 0 ? (
        <Card padding="lg" elevation="sm" className="space-y-5 bg-surface text-center">
          <div className="mx-auto max-w-lg space-y-2">
            <h2 className="type-h3 text-foreground">No rooms available yet</h2>
            <p className="type-body-sm text-muted-foreground">
              The AI Room Designer works inside an existing project and room.
              Create a project and room once the project management workspace is
              connected, or return to your dashboard overview.
            </p>
          </div>
          <div className="flex flex-wrap items-center justify-center gap-3">
            <Link
              href="/dashboard"
              className={buttonVariants({ variant: "primary", size: "md" })}
            >
              Go to Dashboard
            </Link>
            <Link
              href="/#explore-styles"
              className={buttonVariants({ variant: "outline", size: "md" })}
            >
              Explore Interior Styles
            </Link>
          </div>
        </Card>
      ) : (
        <div className="space-y-6">
          {data.projects.map((project) => {
            const statusMeta = PROJECT_STATUS_META[project.status];
            return (
              <section
                key={project.id}
                aria-labelledby={`designer-project-${project.id}`}
                className="space-y-3"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2.5">
                    <h2
                      id={`designer-project-${project.id}`}
                      className="type-h3 text-foreground"
                    >
                      {project.title}
                    </h2>
                    <Badge variant={statusMeta.variant}>
                      {statusMeta.label}
                    </Badge>
                  </div>
                  <span className="type-caption text-muted-foreground tabular-nums">
                    {project.rooms.length}{" "}
                    {project.rooms.length === 1 ? "room" : "rooms"}
                  </span>
                </div>

                {project.rooms.length === 0 ? (
                  <Card padding="md" elevation="none" className="bg-surface">
                    <p className="type-body-sm text-muted-foreground">
                      No rooms have been added to this project yet.
                    </p>
                  </Card>
                ) : (
                  <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
                    {project.rooms.map((room) => (
                      <Card
                        key={room.id}
                        as="article"
                        padding="md"
                        elevation="sm"
                        className="flex flex-col justify-between gap-4 bg-surface"
                      >
                        <div className="space-y-2">
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <Badge variant="neutral">
                              {getRoomTypeLabel(room.roomType)}
                            </Badge>
                            <Badge
                              variant={
                                room.hasOriginalImage ? "success" : "warning"
                              }
                            >
                              {room.hasOriginalImage
                                ? "Photo Ready"
                                : "No Photo"}
                            </Badge>
                          </div>
                          <h3 className="type-h4 text-foreground">
                            {room.name}
                          </h3>
                          {project.status === "archived" ? (
                            <p className="type-caption text-warning-foreground">
                              Read-only archived project
                            </p>
                          ) : null}
                        </div>

                        <div className="space-y-2">
                          <Link
                            href={`/projects/${project.id}/rooms/${room.id}`}
                            className={buttonVariants({
                              variant:
                                project.status === "archived"
                                  ? "outline"
                                  : "primary",
                              size: "sm",
                              fullWidth: true,
                            })}
                          >
                            <span>Open Room Workspace</span>
                            <ArrowRightIcon />
                          </Link>
                          <Link
                            href={`/projects/${project.id}/rooms/${room.id}/designer`}
                            className={buttonVariants({
                              variant: "outline",
                              size: "sm",
                              fullWidth: true,
                            })}
                          >
                            <span>
                              {project.status === "archived"
                                ? "View Room History"
                                : "Open Designer"}
                            </span>
                            <ArrowRightIcon />
                          </Link>
                        </div>
                      </Card>
                    ))}
                  </div>
                )}
              </section>
            );
          })}
        </div>
      )}
    </div>
  );
}
