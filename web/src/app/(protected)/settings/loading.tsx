import { Card } from "@/components/ui";

/**
 * Calm editorial loading skeleton matching /settings desktop and mobile proportions.
 */
export default function SettingsLoading() {
  return (
    <div aria-busy="true" aria-live="polite" className="space-y-8">
      <span className="sr-only">Loading account settings...</span>

      <div className="space-y-3 border-b border-border pb-6">
        <div className="h-3 w-28 animate-pulse rounded bg-secondary" />
        <div className="h-10 w-72 max-w-full animate-pulse rounded-lg bg-secondary" />
        <div className="h-5 w-96 max-w-full animate-pulse rounded bg-secondary" />
      </div>

      <div className="flex flex-col gap-6 lg:flex-row lg:items-start lg:gap-8">
        <div className="flex flex-wrap gap-2 lg:w-64 lg:flex-col lg:gap-2">
          {[0, 1, 2, 3].map((item) => (
            <div
              key={item}
              className="h-12 w-36 animate-pulse rounded-xl bg-secondary lg:w-full"
            />
          ))}
        </div>

        <Card padding="lg" elevation="sm" className="min-w-0 flex-1 space-y-6 bg-surface">
          <div className="space-y-2 border-b border-border pb-5">
            <div className="h-7 w-40 animate-pulse rounded bg-secondary" />
            <div className="h-4 w-72 max-w-full animate-pulse rounded bg-secondary" />
          </div>
          <div className="h-24 animate-pulse rounded-xl bg-secondary" />
          <div className="grid gap-5 sm:grid-cols-2">
            <div className="h-14 animate-pulse rounded-lg bg-secondary" />
            <div className="h-14 animate-pulse rounded-lg bg-secondary" />
          </div>
        </Card>
      </div>
    </div>
  );
}
