import { Card } from "@/components/ui";

/**
 * Non-blocking editorial skeleton preserving dashboard layout geometry during server loads.
 */
export default function DashboardLoading() {
  return (
    <div
      aria-busy="true"
      aria-live="polite"
      className="space-y-8 sm:space-y-10 lg:space-y-12"
    >
      <span className="sr-only">Loading Ruumivo studio workspace...</span>

      <div className="flex flex-col justify-between gap-4 border-b border-border pb-6 sm:flex-row sm:items-end sm:pb-8">
        <div className="space-y-3">
          <div className="h-3 w-28 animate-pulse rounded bg-secondary" />
          <div className="h-10 w-64 max-w-full animate-pulse rounded-lg bg-secondary" />
          <div className="h-5 w-72 max-w-full animate-pulse rounded bg-secondary" />
        </div>
        <div className="h-11 w-44 animate-pulse rounded-lg bg-secondary" />
      </div>

      <Card padding="none" elevation="sm" className="overflow-hidden bg-surface">
        <div className="grid lg:grid-cols-12">
          <div className="space-y-4 p-6 sm:p-8 lg:col-span-7 lg:p-10">
            <div className="h-6 w-40 animate-pulse rounded-full bg-secondary" />
            <div className="h-9 w-80 max-w-full animate-pulse rounded-lg bg-secondary" />
            <div className="h-5 w-96 max-w-full animate-pulse rounded bg-secondary" />
            <div className="pt-4">
              <div className="h-11 w-44 animate-pulse rounded-lg bg-secondary" />
            </div>
          </div>
          <div className="min-h-[230px] animate-pulse bg-secondary lg:col-span-5" />
        </div>
      </Card>

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {[0, 1, 2, 3].map((index) => (
          <Card key={index} padding="md" elevation="none" className="space-y-3 bg-surface">
            <div className="h-3.5 w-24 animate-pulse rounded bg-secondary" />
            <div className="h-8 w-12 animate-pulse rounded bg-secondary" />
            <div className="h-3 w-32 animate-pulse rounded bg-secondary" />
          </Card>
        ))}
      </div>

      <div className="grid gap-5 md:grid-cols-2">
        {[0, 1].map((index) => (
          <Card key={index} padding="none" elevation="sm" className="overflow-hidden bg-surface">
            <div className="h-36 animate-pulse bg-secondary" />
            <div className="space-y-3 p-6">
              <div className="h-5 w-20 animate-pulse rounded-full bg-secondary" />
              <div className="h-6 w-48 animate-pulse rounded bg-secondary" />
              <div className="h-4 w-full animate-pulse rounded bg-secondary" />
            </div>
          </Card>
        ))}
      </div>
    </div>
  );
}
