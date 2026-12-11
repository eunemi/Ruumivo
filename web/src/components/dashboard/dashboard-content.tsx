import { FormStatus } from "@/components/auth/form-status";
import { DashboardMetrics } from "@/components/dashboard/dashboard-metrics";
import { DashboardWelcomeSection } from "@/components/dashboard/dashboard-welcome-section";
import { InspirationSection } from "@/components/dashboard/inspiration-section";
import { MyProjectsSection } from "@/components/dashboard/my-projects-section";
import { RecentAndSavedDesigns } from "@/components/dashboard/recent-and-saved-designs";
import { StartDesigningCard } from "@/components/dashboard/start-designing-card";
import type { DashboardOverviewData } from "@/types/dashboard";

export interface DashboardContentProps {
  readonly data: DashboardOverviewData;
  readonly showEmailVerifiedNotice?: boolean;
}

/**
 * Composes Ruumivo's authenticated overview workspace from server-verified user, project, and style data.
 */
export function DashboardContent({
  data,
  showEmailVerifiedNotice = false,
}: DashboardContentProps) {
  return (
    <div className="space-y-8 sm:space-y-10 lg:space-y-12">
      {showEmailVerifiedNotice ? (
        <FormStatus
          tone="success"
          title="Email verified"
          message="Your email address has been confirmed and your Ruumivo workspace is ready."
        />
      ) : null}

      <DashboardWelcomeSection firstName={data.user.firstName} />

      <StartDesigningCard />

      <DashboardMetrics projectsState={data.projectsState} />

      <MyProjectsSection projectsState={data.projectsState} />

      <RecentAndSavedDesigns />

      <InspirationSection styles={data.inspirationStyles} />
    </div>
  );
}
