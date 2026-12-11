import Link from "next/link";
import { RuumivoWordmark } from "@/components/brand/ruumivo-wordmark";
import { DashboardNavList } from "@/components/dashboard/dashboard-nav-list";

/**
 * Persistent editorial desktop navigation rail for protected studio workspace routes.
 */
export function AppSidebar() {
  return (
    <aside
      aria-label="Workspace sidebar"
      className="hidden lg:sticky lg:top-0 lg:flex lg:h-dvh lg:w-[252px] lg:shrink-0 lg:flex-col lg:overflow-y-auto lg:border-r lg:border-border lg:bg-surface/90 lg:px-4 lg:py-6"
    >
      <div className="mb-6 flex items-baseline justify-between gap-2 px-2">
        <Link
          href="/"
          className="inline-flex flex-col gap-0.5 rounded-md focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-ring"
          aria-label="Ruumivo public homepage"
        >
          <RuumivoWordmark size="sm" />
          <span className="type-caption text-muted-foreground">
            Design Workspace
          </span>
        </Link>
      </div>

      <DashboardNavList />
    </aside>
  );
}
