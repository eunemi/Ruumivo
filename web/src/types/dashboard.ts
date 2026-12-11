import type { InteriorStyle } from "@/types/interior-style";

export type ProjectStatus = "draft" | "active" | "archived";

export interface DashboardProjectSummary {
  readonly id: string;
  readonly title: string;
  readonly description: string | null;
  readonly status: ProjectStatus;
  readonly updatedAt: string;
  readonly roomCount: number;
}

export interface DashboardProjectMetrics {
  readonly totalProjects: number;
  readonly activeProjects: number;
  readonly draftProjects: number;
}

export type DashboardProjectsLoadState =
  | {
      readonly status: "ready";
      readonly projects: ReadonlyArray<DashboardProjectSummary>;
      readonly metrics: DashboardProjectMetrics;
    }
  | {
      readonly status: "error";
      readonly message: string;
    };

export interface DashboardUserViewModel {
  readonly displayName: string;
  readonly firstName: string | null;
  readonly initials: string;
  readonly email: string | null;
  readonly preferredCurrency: string;
}

export interface DashboardOverviewData {
  readonly user: DashboardUserViewModel;
  readonly projectsState: DashboardProjectsLoadState;
  readonly inspirationStyles: ReadonlyArray<InteriorStyle>;
}
