import { DashboardIcon } from "@/components/dashboard/dashboard-icons";
import { buttonVariants } from "@/components/ui";
import { DASHBOARD_PRIMARY_CTA } from "@/config/dashboard-navigation";
import { cn } from "@/lib/cn";

export interface DashboardWelcomeSectionProps {
  readonly firstName: string | null;
}

/**
 * Personalized editorial studio header greeting the authenticated user by verified first name.
 */
export function DashboardWelcomeSection({
  firstName,
}: DashboardWelcomeSectionProps) {
  const greeting = firstName
    ? `Welcome back, ${firstName}.`
    : "Welcome to Ruumivo.";

  return (
    <section
      aria-labelledby="dashboard-welcome-heading"
      className="flex flex-col justify-between gap-5 border-b border-border pb-6 sm:flex-row sm:items-end sm:pb-8"
    >
      <div className="space-y-2">
        <p className="type-label text-primary">Ruumivo Studio</p>
        <h1 id="dashboard-welcome-heading" className="type-h1 text-foreground">
          {greeting}
        </h1>
        <p className="type-body-lg max-w-xl text-muted-foreground">
          Let&apos;s create a space that feels like you.
        </p>
      </div>

      <div className="shrink-0">
        <button
          type="button"
          aria-disabled="true"
          title={
            DASHBOARD_PRIMARY_CTA.title ??
            "AI Room Designer (/studio) coming in an upcoming phase"
          }
          aria-label="Create New Design — Coming soon"
          className={cn(
            buttonVariants({ variant: "primary", size: "md" }),
            "w-full cursor-not-allowed gap-2.5 opacity-90 sm:w-auto",
          )}
        >
          <DashboardIcon name="designer" />
          <span>Create New Design</span>
          <span className="rounded-full bg-primary-foreground/18 px-2 py-0.5 text-[11px] font-medium text-primary-foreground">
            Soon
          </span>
        </button>
      </div>
    </section>
  );
}
