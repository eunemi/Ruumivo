import { Badge, Card } from "@/components/ui";
import type { DashboardProjectsLoadState } from "@/types/dashboard";

export interface DashboardMetricsProps {
  readonly projectsState: DashboardProjectsLoadState;
}

interface MetricCardItem {
  readonly id: string;
  readonly label: string;
  readonly value: string;
  readonly note: string;
  readonly pending?: boolean;
}

/**
 * Lightweight user workspace metrics backed strictly by authorized PostgreSQL counts.
 * Never fabricates design counts for unimplemented tables or masks query failures.
 */
export function DashboardMetrics({ projectsState }: DashboardMetricsProps) {
  const isReady = projectsState.status === "ready";

  const items: ReadonlyArray<MetricCardItem> = [
    {
      id: "total-projects",
      label: "Total Projects",
      value: isReady ? String(projectsState.metrics.totalProjects) : "—",
      note: isReady ? "All spaces in your studio" : "Count unavailable",
    },
    {
      id: "active-projects",
      label: "Active Projects",
      value: isReady ? String(projectsState.metrics.activeProjects) : "—",
      note: isReady ? "Currently in progress" : "Count unavailable",
    },
    {
      id: "draft-projects",
      label: "Draft Projects",
      value: isReady ? String(projectsState.metrics.draftProjects) : "—",
      note: isReady ? "Saved early room briefs" : "Count unavailable",
    },
    {
      id: "completed-designs",
      label: "Completed Designs",
      value: "—",
      note: "Available with AI Room Designer",
      pending: true,
    },
  ];

  return (
    <section aria-labelledby="dashboard-metrics-heading">
      <h2 id="dashboard-metrics-heading" className="sr-only">
        Workspace Overview Metrics
      </h2>
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {items.map((item) => (
          <Card
            key={item.id}
            as="div"
            padding="md"
            elevation="none"
            className="flex flex-col justify-between gap-2 bg-surface"
          >
            <div className="flex items-center justify-between gap-2">
              <span className="type-caption font-medium text-muted-foreground">
                {item.label}
              </span>
              {item.pending ? (
                <Badge variant="neutral">Pending</Badge>
              ) : null}
            </div>
            <p className="font-serif text-3xl font-medium tracking-[-0.02em] text-foreground tabular-nums">
              {item.value}
            </p>
            <p className="type-caption text-muted-foreground">{item.note}</p>
          </Card>
        ))}
      </div>
    </section>
  );
}
